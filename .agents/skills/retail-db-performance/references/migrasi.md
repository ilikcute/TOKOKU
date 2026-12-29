# Migrasi dan backup

## Migrasi (WAJIB)
- Semua perubahan skema lewat `MigrationStep` baru di `app/migrations.py` dengan ID berikutnya. Jangan mengubah langkah yang sudah pernah dirilis.
- Idempoten: aman dijalankan ulang. Cek dampak di MySQL dan SQLite.
- Perbarui `models.py` dan skema SQL instalasi baru agar sama dengan hasil migrasi.
- Index pada tabel besar: `ALGORITHM=INPLACE, LOCK=NONE` bila didukung.
- DROP, ubah tipe, atau backfill: minta persetujuan, backup dulu, jelaskan cara kembali.
- Uji pada salinan database versi rilis sebelumnya, bukan hanya database kosong.

## Backup
- Backup sebelum update di server. Sekali-sekali uji restore; backup yang belum pernah di-restore belum terbukti.
- Restore dan migrasi tidak berjalan saat kasir masih bertransaksi.
