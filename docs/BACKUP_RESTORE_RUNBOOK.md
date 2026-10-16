# 🛡️ Runbook & Panduan Pemulihan Bencana: Backup, Restore & Penjadwalan Database TOKOKU

Dokumen ini memuat panduan lengkap arsitektur, prosedur operasional harian, dan instruksi pemulihan bencana (*Disaster Recovery*) untuk database aplikasi **TOKOKU POS & Inventory**.

---

## 📑 1. Ikhtisar Arsitektur & Jaminan Keamanan

Fitur Backup & Restore TOKOKU dibangun dengan prinsip **Zero-Data-Loss**, perlindungan berlapis, dan keamanan tingkat enterprise:

| Pilar Keamanan | Mekanisme Teknis | Manfaat Operasional |
|---|---|---|
| **Mysqldump Kredensial Terisolasi** | Menggunakan temporary `.cnf` file yang langsung dihapus dari disk pasca-eksekusi. | Kredensial database (username/password) **tidak pernah** terlihat di command line / Process Manager OS. |
| **Pencadangan Ganda (Dual-Engine)** | Backup simultan MySQL (`pos_inventory_db`) ke `.sql` dan SQLite mirror (`tokoku.db`) ke `.db`. | Menjamin ketersediaan data di server utama sekaligus cache/fallback lokal offline. |
| **Integritas SHA-256 Sidecar** | Setiap file backup dilengkapi sidecar file `.sha256` dengan pola `tokoku_(mysql|sqlite)_YYYYMMDD_HHMMSS.(sql|db).sha256`. | Deteksi otomatis file rusak / *tampered* sebelum proses restore diizinkan jalan. |
| **Uji Restore Terisolasi Otomatis** | Melakukan auto-restore ke database uji coba (*disposable DB*) dan memvalidasi keutuhan 43 tabel (termasuk modul AP/AR, General Ledger, CoA, dan Moving Average Costing). | Backup hanya dinyatakan sah (`SUCCESS`) jika dump SQL benar-benar terbukti bisa direstore. |
| **Safety Net Pre-Restore** | Sebelum restore menimpa database aktif, sistem otomatis mem-backup database eksisting ke `backups/pre_restore_safety/`. | Mencegah kehilangan data bila pengguna salah memilih file backup atau proses restore terinterupsi. |
| **RBAC & Otorisasi Khusus Admin** | Menu Restore hanya dapat dibuka oleh role `ADMIN`/`SUPERADMIN` dan mewajibkan input ulang password. | Mencegah kasir atau operator biasa melakukan overwrite database. |

---

## ⏰ 2. Penjadwalan Otomatis (Windows Task Scheduler)

Pencadangan database berjalan otomatis setiap hari tanpa perlu membuka aplikasi TOKOKU melalui **Windows Task Scheduler**:

### Komponen Penjadwalan:
- **Nama Task OS**: `TOKOKU_Database_AutoBackup`
- **Runner Script**: `tools/scheduled_backup_runner.py`
- **Konfigurasi**: `backup_schedule_config.json`
- **File Log**: `logs/scheduled_backup.log`
- **Jadwal Default**: Setiap hari (**DAILY**) pukul **23:00 WIB**.

### Pre-Flight Health Check (Proteksi Laragon Offline):
1. Runner script selalu melakukan *pre-flight ping* koneksi ke MySQL server (timeout 4 detik).
2. **Jika MySQL Service Tidak Aktif (Laragon belum dibuka):**
   - Runner **tidak crash** dan tidak menggantung.
   - Backup SQLite tetap berjalan lancar secara independen.
   - Status dicatat ke log: `[PRE-FLIGHT ERROR] MySQL service tidak aktif - kemungkinan Laragon belum dibuka manual`.
   - Notifikasi darurat langsung dikirimkan ke **Telegram Owner/Admin** agar segera dilakukan tindak lanjut di pagi hari.

### Akun Eksekusi Windows (`Run As User`):
- **Default (Interactive User)**: Berjalan sebagai akun pengguna yang sedang login (`Rahmad_Solikin`). Task berjalan saat sesi pengguna aktif.
- **Opsi SYSTEM (Unattended / Komputer Restart Tanpa Login)**:
  Untuk menjalankan backup otomatis bahkan saat komputer restart dan belum ada user yang login:
  1. Buka **Command Prompt (CMD)** atau **PowerShell** sebagai **Administrator** (*Run as administrator*).
  2. Jalankan perintah berikut:
     ```cmd
     schtasks /Change /TN "TOKOKU_Database_AutoBackup" /RU SYSTEM
     ```
  3. Verifikasi dengan perintah:
     ```cmd
     schtasks /Query /TN "TOKOKU_Database_AutoBackup" /V /FO LIST
     ```
     Pastikan baris `Run As User:` bernilai `SYSTEM`.

---

## 🚨 3. Prosedur Pemulihan Bencana (Disaster Recovery Runbook)

### Skenario A: Pemulihan via Antarmuka Grafis TOKOKU (GUI)
1. Buka aplikasi TOKOKU dan login dengan akun **Administrator**.
2. Buka menu **Pengaturan ➔ 2. Backup & Restore Database** (atau tekan tab **🔄 Restore Database**).
3. Klik tombol **📂 Pilih File Backup...** dan pilih file `.sql` (untuk MySQL) atau `.db` (untuk SQLite).
4. Periksa kotak informasi pratinjau:
   - Pastikan **Tipe Database** sesuai.
   - Pastikan **Status SHA-256** bernilai `VALID & COCOK ✅`.
5. Klik tombol **⚠️ Mulai Restore Database...**.
6. Masukkan password akun Administrator pada modal konfirmasi otorisasi.
7. Klik **Konfirmasi YES** pada dialog peringatan mutlak.
8. Sistem akan:
   - Membuat Safety Net backup database saat ini ke `backups/pre_restore_safety/`.
   - Menjalankan restore dan validasi keutuhan tabel.
   - Menampilkan ringkasan jumlah tabel, produk, dan user yang berhasil dipulihkan.

---

### Skenario B: Pemulihan Manual via Terminal / Command Line (Emergency Mode)
Jika aplikasi GUI tidak dapat dibuka, restore dapat dilakukan langsung dari terminal:

```bash
# Pindah ke direktori proyek
cd D:\KANTOR\Python\TOKOKU

# Jalankan skrip restore mandiri
python -c "from tools.backup_db import run_database_restore; res = run_database_restore('backups/tokoku_mysql_YYYYMMDD_HHMMSS.sql'); print(res)"
```

---

## 📁 4. Struktur File & Folder Backup

```text
TOKOKU/
├── backups/                                    # Folder penyimpanan backup utama
│   ├── tokoku_mysql_20260829_115312.sql       # Dump MySQL terverifikasi
│   ├── tokoku_mysql_20260829_115312.sql.sha256# Sidecar Checksum SHA-256
│   ├── tokoku_sqlite_20260829_115314.db      # Database SQLite terverifikasi
│   ├── tokoku_sqlite_20260829_115314.db.sha256# Sidecar Checksum SHA-256
│   └── pre_restore_safety/                    # Safety Net Otomatis sebelum proses restore
│       ├── tokoku_mysql_safety_pre_restore_20260829_115000.sql
│       └── tokoku_sqlite_safety_pre_restore_20260829_115000.db
├── logs/
│   └── scheduled_backup.log                   # Catatan eksekusi Task Scheduler harian
├── backup_schedule_config.json                # Konfigurasi penjadwalan & retensi
└── tools/
    ├── backup_db.py                           # Core Enterprise Engine (Backup & Restore)
    ├── windows_task_scheduler.py              # Wrapper schtasks OS Windows
    └── scheduled_backup_runner.py             # CLI Runner dengan Pre-flight check
```

---

## 🔧 5. Kebijakan Retensi & Pembersihan Otomatis

Untuk mencegah kepenuhan ruang hard disk, sistem retensi otomatis mengevaluasi file backup setiap kali runner selesai:
- **`retention_max_files` (Default: 14 file per tipe DB)**: Mempertahankan maksimal 14 file backup terbaru untuk MySQL dan 14 file terbaru untuk SQLite.
- **`retention_days` (Default: 30 hari)**: File yang lebih tua dari 30 hari akan dihapus otomatis beserta file `.sha256` pasangannya.
- File Safety Net di dalam subfolder `backups/pre_restore_safety/` dilindungi secara terpisah dan tidak terpengaruh oleh pembersihan harian.
