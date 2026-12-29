---
name: desktop-retail-ui
description: Aturan UI/UX dan performa untuk aplikasi desktop retail berbasis Python Tkinter + ttk (POS/kasir, Inventory, Akuntansi, HRIS), skala menengah dan besar. Gunakan SETIAP KALI membuat, mengubah, memperbaiki, atau me-review layar, dialog, form, tabel, tema, komponen, atau tampilan yang lambat atau macet, meskipun user tidak menyebut "UI". Jangan dipakai untuk aplikasi web.
---

# UI/UX Desktop Retail (Tkinter + ttk, Windows)

**WAJIB** = harus dipenuhi. **DISARANKAN** = boleh dilanggar dengan alasan yang dijelaskan.

## Stack
| Lapisan | Teknologi |
|---|---|
| UI desktop | Python, Tkinter + ttk. `CTkFrame`/`CTkEntry` yang sudah ada boleh tetap |
| API | FastAPI |
| Database pusat | MySQL (sumber kebenaran) |
| Database lokal | SQLite (mirror untuk offline) |

- **WAJIB** Jangan menambah widget CustomTkinter baru atau memigrasi yang lama tanpa diminta.
- **WAJIB** Alur data: layar → `api_client` → FastAPI pusat (MySQL), atau FastAPI lokal (SQLite) saat offline. Lihat [arsitektur](references/arsitektur.md).
- **WAJIB** Layar tidak berisi SQL, panggilan HTTP, atau rahasia koneksi.
- **WAJIB** Skill ini mengalahkan aturan tampilan di `gemini.md`, `AGENTS.md`, atau docstring bila bertentangan. Laporkan bentrokannya.
- **WAJIB** Pakai yang sudah ada: `desktop/styles.py`, `spacing.py`, `design_system.py`, `views/button_helper.py`, `views/modal_helper.py` (`StandardModal`). Pemetaan komponen ada di `references/komponen.md`.
- **WAJIB** Tema dan komponen di satu tempat. Layar tidak membuat gaya sendiri.
- **WAJIB** Baca versi dan library dari `requirements.txt` atau `pyproject.toml`. Jangan menambah dependensi tanpa persetujuan.
- Struktur folder yang sudah ada diikuti, jangan dirombak hanya demi nama di skill ini.

## Peta proyek
- Baca `docs/ROUTING_MAP.md` (bila belum ada, buat dengan `python tools/generate_routing_map.py`) untuk menemukan form, dialog anak, endpoint, dan izin sebelum mengubah layar. File itu dibuat otomatis, jangan diedit manual.
- Menu baru didaftarkan di `desktop/navigation_registry.py`. View menyediakan `load_data()`.
- Setelah mengubah form atau endpoint, jalankan `python tools/generate_routing_map.py`.

- `docs/PRD.md` untuk cakupan fitur dan `docs/ERD.md` untuk relasi dan enum, bila ada. Bila dokumen berbeda dengan kode, ikuti kode dan laporkan.
- Cakupan skill: aplikasi desktop. Halaman web mobile (opname) di luar cakupan.

## Referensi yang dibaca
- Selalu untuk tugas tampilan: [komponen](references/komponen.md).
- Data, API, database, offline, atau sinkronisasi: [arsitektur](references/arsitektur.md).
- Data, database, jaringan, cetak, tabel, atau layar lambat: [performa](references/performa.md).
- Layar PR, PO, penerimaan, retur: [pengadaan](references/pengadaan.md). Layar `report_*`: [laporan](references/laporan.md). Struk, barcode, price tag, dokumen: [cetak](references/cetak.md).
- Pengaturan, hak akses, backup, reset: [pengaturan](references/pengaturan.md). Shift dan tutup periode: [periode](references/periode.md). Form `master_*`: [masterdata](references/masterdata.md).
- AP, AR, aktiva tetap, saldo awal ada di akuntansi; jadwal, lembur, ID card ada di hris.
- Sesuai modul: [pos](references/pos.md), [inventory](references/inventory.md), [akuntansi](references/akuntansi.md), [hris](references/hris.md).

## Prosedur kerja (WAJIB)
1. Baca kode layar dan komponen bersama yang dipakainya.
2. Tampilkan tabel audit: aturan, kondisi sekarang, perbaikan.
3. Perbaiki di sumbernya. Masalah berulang diperbaiki di tema atau komponen, lalu daftar layar yang terdampak.
4. Jangan ubah query, penyimpanan, perhitungan, atau format data untuk mesin tanpa diminta. Buka form lalu Simpan tanpa perubahan tidak boleh mengubah data.
5. Verifikasi di aplikasi berjalan: 1366×768 dan 1920×1080, skala Windows 100% dan 125% (150% DISARANKAN).
6. Lapor per aturan: Lolos, Gagal, atau Belum diuji. Test nilai konfigurasi bukan bukti tampilan.

## Jaga isi layar (WAJIB, mengalahkan aturan visual)
Refactor tampilan hanya mengubah gaya dan susunan, bukan isi.
- Dilarang menghapus, menggabungkan, menurunkan derajat, atau mengganti nama kartu, kolom, filter, tombol, tab, menu, pintasan, field, atau shortcut tanpa persetujuan eksplisit user.
- Acuan isi adalah kode sebelum diubah. `ROUTING_MAP.md` dan `docs/PRD.md` dipakai sebagai pemeriksaan silang, bukan alasan menghapus yang tidak tercantum di sana.
- Sebelum mengubah, buat inventaris elemen beserta aksi klik dan izinnya. Sesudahnya, cocokkan satu per satu dan laporkan selisihnya. Selisih tanpa persetujuan berarti Gagal.
- Saran mengurangi isi boleh ditulis terpisah, jangan langsung diterapkan.

## Perubahan visual kecil
Berlaku bila hanya satu layar, tanpa mengubah helper, tema, atau logika. Audit cukup 3–5 baris dan laporan hanya untuk aturan yang tersentuh. Aturan jaga isi layar dan verifikasi di aplikasi tetap berlaku.

## Test
Jalankan test yang menyentuh layar atau helper terkait (`tests/test_*ui*.py`, `*gui*`, `*dashboard*`, dan sejenisnya) sesuai `gemini.md`. Test yang gagal jangan diubah hanya agar lulus tanpa penjelasan. Test lulus bukan bukti tampilan.

## Token (nama asli di kode, jangan membuat alias atau hex baru)
Impor dari `desktop/styles.py`:

| Peran | Token |
|---|---|
| Primary, hover, active, soft | `COLOR_PRIMARY`, `COLOR_PRIMARY_HOVER`, `COLOR_PRIMARY_ACTIVE`, `COLOR_PRIMARY_SOFT` |
| Latar halaman, card | `BG_MAIN`, `BG_SURFACE_CARD` |
| Garis, tepi kontrol, fokus | `BORDER_DEFAULT`, `BORDER_CONTROL`, `BORDER_FOCUS` |
| Teks | `TEXT_PRIMARY`, `TEXT_SECONDARY`, `TEXT_MUTED`, `TEXT_ON_PRIMARY` |
| Sukses | `COLOR_SUCCESS`, `BG_SUCCESS`, `TEXT_SUCCESS` |
| Peringatan | `COLOR_WARNING`, `BG_WARNING`, `TEXT_WARNING` |
| Error | `COLOR_DANGER`, `BG_ERROR`, `TEXT_ERROR` |
| Info | `COLOR_INFO`, `BG_INFO`, `TEXT_INFO` |

- Spasi: `SP_4` sampai `SP_64` dari `desktop/spacing.py`. Jangan memakai alias transisi `SP_2/6/10/14/20` di kode baru.
- Font: `font_px(px, weight)`. Ukuran: caption 12, tabel/input 14, H3 16 bold, H2 24 bold, total 32 bold atau lebih. Konstanta `FONT_*` berukuran point dimigrasi hanya bila diminta.
- Ukuran dan DPI: `scale_dpi()`.
- Tombol: `UIButton` atau `create_btn_*` dari `views/button_helper.py`. `create_btn_success` boleh tetap di kode lama; untuk tombol Simpan / Posting / Bayar **baru** wajib `create_btn_primary` (bukan success). Aksi utama memakai `size="md"` secara eksplisit.
- Jangan dipakai di UI baru: `BG_MODAL_HEADER`, `COLOR_PURPLE`, token banner gelap (`BG_DARK_*`).
- `PRINT_INK_BLACK` dan warna cetak hanya untuk pratinjau dan hasil cetak.

## Aturan visual (WAJIB)
- Spasi hanya dari `SPACE`. White space cukup, tidak sesak.
- Radius 0 diterima. Tanpa tepi hitam, gunakan `BORDER_CONTROL`.
- Tanpa pita header berwarna. Tanpa bingkai di dalam bingkai, kelompokkan dengan judul dan jarak.
- Satu primary per konteks atau mode yang sedang aktif. Hijau, oranye, merah hanya untuk status atau bahaya.
- Status tidak hanya lewat warna. Kontras teks minimal 4,5:1.
- Judul Title Case. Jangan mengulang judul title bar. Tanpa subjudul yang menjelaskan hal jelas.
- Tidak ada teks terpotong. Panel mengisi ruang (`sticky="nsew"`, `weight=1`). Tidak ada scroll selagi masih ada ruang kosong.
- Format: `Rp 1.250.000`, `26 Des 2026`, `14.30`, `12,5%`.

## Skala menengah dan besar (WAJIB)
- Menu dan aksi mengikuti permission key granular (`has_permission`, `app/permissions_registry.py`), bukan nama role. Server atau lapisan data tetap memeriksa izin.
- Cabang aktif selalu terlihat. Data antar cabang tidak tercampur.
- Status offline terlihat jelas, beserta data yang belum tersinkron.
- Aksi penting tercatat di audit trail: siapa, kapan, sebelum, sesudah.
