---
name: retail-domain
description: Aturan bisnis proyek retail TOKOKU (QRIS dan pembayaran, POS, Inventory, Akuntansi, Telegram, HRIS). Gunakan SETIAP KALI menambah atau mengubah alur, fitur, status, hak akses, atau perhitungan di bidang tersebut, meskipun user tidak menyebut "aturan bisnis". Tampilan memakai desktop-retail-ui; query, transaksi, dan keamanan memakai retail-db-performance.
---

# Aturan bisnis retail

**Aplikasi sudah dipakai paralel di toko.** Audit dan uji di database uji dulu. Jangan mengubah data produksi, perhitungan stok, HPP, atau jurnal tanpa persetujuan, backup, dan cara kembali.

- **WAJIB** Baca kode yang ada dulu. Aturan yang belum diputuskan pemilik (batas diskon, toleransi selisih, siapa menyetujui) ditanyakan, jangan dikarang.
- **WAJIB** Uang, stok, dan jurnal konsisten dalam satu kejadian. Koreksi lewat transaksi balik, bukan hapus.
- **WAJIB** Aksi sensitif mengikuti permission key dan tercatat di audit trail.

## Bidang
- QRIS: [qris](references/qris.md). Tunai, debit, tempo, poin, split: [pembayaran](references/pembayaran.md)
- POS: [pos](references/pos.md). Inventory: [inventory](references/inventory.md). Akuntansi: [akuntansi](references/akuntansi.md).
- Telegram: [telegram](references/telegram.md). Absensi, cuti, jadwal: [hris](references/hris.md).
