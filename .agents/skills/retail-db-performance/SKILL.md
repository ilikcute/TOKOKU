---
name: retail-db-performance
description: Aturan database dan performa untuk proyek retail TOKOKU (FastAPI, SQLAlchemy, MySQL, SQLite, klien Tkinter, build EXE). Gunakan SETIAP KALI menulis atau mengubah query, model, migrasi, index, transaksi, sinkronisasi, laporan, ekspor, impor, build, keamanan, atau kredensial, dan saat ada keluhan lambat, macet, hang, deadlock, data ganda, atau stok tidak cocok, meskipun user tidak menyebut "database". Untuk tampilan pakai desktop-retail-ui.
---

# Database dan Performa

**WAJIB** = harus dipenuhi. **DISARANKAN** = boleh dilanggar dengan alasan.

## Peta
| Hal | Lokasi |
|---|---|
| Engine, pool, mode SQLite | `app/database.py`, `app/config.py` |
| Model | `app/models.py` |
| Migrasi | `app/migrations.py` (`MigrationStep`) |
| Logika bisnis | `app/services/`, `app/routers/` |
| Sinkron offline | `app/sync_service.py`, `desktop/sync_worker.py` |
| Build | `tools/build_all_distributions.py`, `*.spec`, `*.iss` |

## Prinsip (WAJIB)
1. **Data lebih penting daripada kecepatan.** Jangan menukar konsistensi stok, kas, atau jurnal dengan performa.
2. **Ukur dulu.** Catat waktu, jumlah query, dan `EXPLAIN` sebelum mengubah, lalu sesudahnya dengan data yang sama.
3. **Database uji.** Jangan menjalankan migrasi, test, atau eksperimen di database produksi. Pastikan nama database sebelum menjalankan.
4. Satu masalah per perubahan. Jangan menghapus index, kolom, atau data tanpa persetujuan.
5. Lapor: angka sebelum, angka sesudah, dan yang belum diuji.

## Referensi
- Query, index, laporan lambat: [query](references/query.md)
- Transaksi, stok, uang, sinkron: [integritas](references/integritas.md)
- Ubah skema, backup: [migrasi](references/migrasi.md)
- Startup, klien, build EXE: [aplikasi](references/aplikasi.md)
- Kredensial, API, data sensitif: [keamanan](references/keamanan.md)
- Koneksi, server, pemulihan: [ketangguhan](references/ketangguhan.md)
