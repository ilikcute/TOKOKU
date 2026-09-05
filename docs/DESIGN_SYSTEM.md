# Design System Terpusat — Rumusan Baku Form & Antarmuka TOKOKU POS

Dokumen ini adalah **rumusan baku** (single source of truth) untuk konsistensi seluruh
form, modal, dan view aplikasi. Kode sumber standar ada di `desktop/design_system.py`
dan `desktop/spacing.py`.

Setiap nilai spacing / font / warna yang ditulis di kode **WAJIB** merujuk token di
bawah ini — dilarang hardcode angka acak (`padx=7`, `pady=3`, `font=(FONT_NAME, 13)`,
warna `#334155`, dst).

---

## 1. Spacing Scale (Skala Spasi)

Basis grid 8px + nilai pragmatis `2/4/6/10`:

| Token    | Nilai | Penggunaan umum                     |
|----------|-------|-------------------------------------|
| `SP_0`   | 0     | tanpa gap                           |
| `SP_2`   | 2     | tombol berdekatan dlm 1 baris       |
| `SP_4`   | 4     | micro-gap (cekbox, ikon)            |
| `SP_6`   | 6     | jarak normal antar kontrol berdekatan |
| `SP_8`   | 8     | gap antar seksi / paginasi          |
| `SP_10`  | 10    | jarak label -> input (FIELD_GAP_X)  |
| `SP_12`  | 12    | padding dalam kartu                 |
| `SP_16`  | 16    | padding luar halaman / modal        |
| `SP_24`  | 24    | pemisah seksi besar                 |
| `SP_32`  | 32    | pemisah halaman                      |

Konstanta layout standar:

| Konstanta            | Nilai        | Arti                                              |
|----------------------|--------------|---------------------------------------------------|
| `PAGE_PADDING`       | `(16, 12)`   | padding tepi halaman view                         |
| `CARD_PADDING`       | `(12, 10)`   | padding dalam kartu putih (toolbar / form)        |
| `SECTION_GAP_Y`      | `(0, 8)`     | jarak antar seksi vertikal (toolbar -> tabel)     |
| `TREE_VIEW_PADDING`  | `(12, (12,4))` | padding box pohon tabel                        |
| `BUTTON_GAP_DENSE`   | 2            | antar tombol dalam 1 baris toolbar                |
| `BUTTON_GAP`         | 6            | jarak normal antar tombol / kontrol              |
| `FORM_ROW_PADY`      | 8            | jarak vertikal antar baris pada grid form modal   |
| `FORM_LABEL_WIDTH`   | 160          | lebar minimal kolom label field                   |
| `FIELD_GAP_X`        | 10           | jarak label -> input                              |

Helper: `pad(h, v=None)` → `(h,v)`; `hpad(v)`; `vpad(v)`.

### Aturan jarak form yang dibuka (form modal StandardModal)

| Bagian                           | Nilai baku                                  |
|----------------------------------|---------------------------------------------|
| Header modul (teal `#0f766e`)    | tinggi 78 (dgn subtitle) / 56 (tanpa), `padx=16`, `pady=(6,6)` dgn subtitle, `(10,10)` tanpa |
| Jarak header → subtitle          | subtitle `pady=(1,0)`                       |
| Subtitle → kartu konten          | `pady=(10,6)`                               |
| Bottom action bar                | `padx=16`, `pady=10`, tombol di kanan (`padx=(6,0)`) |
| Baris form label → input         | row `pady=8`, input `ipady=4`, label `anchor=w` |
| Judul toolbar → baris aksi       | `pady=(0,6)`                                |

---

## 2. Typography Scale (Skala Font)

| Token                 | Font             | Penggunaan                          |
|-----------------------|------------------|-------------------------------------|
| `FONT_PAGE_TITLE`     | `(FONT_NAME,16,bold)` | judul halaman                   |
| `FONT_SECTION`        | `(FONT_NAME,12,bold)` | judul toolbar / seksi halaman  |
| `FONT_SUB_SECTION`    | `(FONT_NAME,11,bold)` | sub judul dalam kartu           |
| `FONT_LABEL`          | `(FONT_NAME,9,bold)`  | label field form                |
| `FONT_BODY`           | `(FONT_NAME,10)`      | nilai / konten reguler          |
| `FONT_EMPHASIS`       | `(FONT_NAME,10,bold)` | nilai penting (kode, nominal)   |
| `FONT_CAPTION`        | `(FONT_NAME,9)`       | meta / keterangan               |
| `FONT_MICRO`          | `(FONT_NAME,8)`       | paginasi, helper text           |

Gunakan `ds_label(parent, text, kind="...")` agar font & warna otomatis sesuai scale.
`ds_label(kind="caption")` — jangan buat `tk.Label(font=(...))` dengan nilai acak.

### Anti-Teks-Terpotong (Wajib)

- Label statis/dinamis panjang → `ds_label(..., auto_wrap=True)` atau panggil
  `auto_wrap_label(label)` setelah dibuat. Wraplength mengikuti lebar container
  secara dinamis (solved: teks terpotong).
- Judul/subtitle panjang dalam header → `anchor="w"` + `auto_wrap`.
- Jangan hardcode `wraplength=140` dsb. kecuali area cetak fisik (thermal/preview).

---

## 3. Palet Warna (Design Token)

Semua warna dari `desktop/styles.py` (diekspor ulang `design_system.py`):

- Surface: `BG_MAIN #f1f5f9`, `BG_SURFACE_CARD #ffffff`, `BG_INPUT_FIELD #ffffff`,
  `BG_INPUT_MUTED #f8fafc`, `BG_MODAL_CANVAS #f1f5f9`, `BG_MODAL_HEADER #0f766e`.
- Text: `TEXT_PRIMARY #0f172a`, `TEXT_SECONDARY #1e293b`, `TEXT_MUTED #475569`.
- Border: `BORDER_DEFAULT #cbd5e1`, `BORDER_FOCUS #0284c7`, `BORDER_ERROR #dc2626`.
- Status: `COLOR_SUCCESS #16a34a`, `COLOR_DANGER #dc2626`, `COLOR_WARNING #d97706`,
  `COLOR_PRIMARY #0f766e`, `COLOR_BLUE #0284c7`.

Warna non-token yang kini terpakai (harus dipromosikan ke token atau diganti):
`#334155` (74×, mirip `TEXT_MUTED`), `#000000` (38×), `#94a3b8`, `#38bdf8`, `#004d40`
(header modal procurement/barcode, harus `BG_MODAL_HEADER #0f766e`), dll.

---

## 4. Komponen Baku

- **Modal** → `StandardModal` (header teal + card putih + bottom bar + shortcut `Esc`).
  Jangan membuat `tk.Toplevel` + header teal sendiri.
- **Tombol** → factory `create_btn_*` dari `button_helper.py` (ukuran `sm/md/lg/xl`).
- **Paginasi** → `TablePaginator` (sudah memakai `UIButton` outline `sm` + spacing).
- **Kartu** → `build_card()` + `card_inner()`.
- **Toolbar view** → `build_toolbar()` + `toolbar_row()` + `toolbar_title()`.
- **Tabel** → `build_tree_card()` + `setup_treeview_zebra_striping()`.
- **Form modal** → `build_modal_form_canvas()` + `build_form_grid()` + `add_form_row()`
  + `ds_entry()`.

---

## 5. Status Migrasi Full (tuntas 2026-09)

Seluruh `desktop/views/*.py` telah dinormalisasi ke design system (G1→G5, lihat
riwayat commit). Setiap view/modal kini memakai `SP_*` untuk spacing, font sesuai
`FONT_*` scale, dan warna dari design token. Sisa literal yang dibiarkan hanyalah
nilai yang sengaja bersifat fisik/lingkungan:

- **Area cetak fisik** (barcode/thermal/tag): ukuran font 5/6/7/36/46, `wraplength=`
  preview label, tinta `#000000`, warna kertas — JANGAN diubah.
- **`ipadx`/`ipady`** height boost entry — bukan padding layout.
- **Tint semantik** `#f0fdf4 / #f0fdfa / #ecfdf5 / #ccfbf1 / #fef2f2 / #fffbeb /
  #99f6e4 / dst` — peta status / peringatan.
- **`main_window.py`** (folder `desktop/`, di luar scope audit view) — header/sidebar
  shell; jika ingin konsisten penuh, migrasikan terpisah.

### Audit pasca-migrasi: teks terpotong & konten terdesak (2026-09)
Dilakukan probe runtime (Tk alpha-0 nyata, bukan grep statis) atas 22 modal turunan
`StandardModal`:

- **Overflow vertikal**: semua `content_overflow=False, win_overflow=False` — dua koreksi
  nyata `database_reset_dialog.py` & `pos_sales_return_modal.py` dipindah ke pola body
  scrollable (mirip `DatabaseConfigDialog`); dialoglain (About/Shortcuts/Konfig DB/RBAC)
  memang sudah scrollable dari awal.
- **Overflow horizontal (label/radio terpotong)**: Afterguard `auto_wrap_label` kini
  menghitung lebar pakai `avail = container - 2*(padx+highlightthickness+bd)` (sebelumnya
  memakai lebar container mentah sehingga `wraplength` lebih besar dari ruang label, mis.
  549 vs 531). Hasil probe: seluruh 9 dialog tersangka **CLEAN** (About x3, Backup x2,
  DatabaseConfig warning, DatabaseReset note, KKSO info, Payment x2, POSSalesReturn warn,
  ReceiptTemplate, Shortcuts x2).
- **Regresi**: `python -m py_compile` seluruh `desktop` OK; `pytest` = **173 passed**.

### Kabar terakhir (target → hasil)
| Ukuran | Sebelum | Sesudah |
|--------|---------|---------|
| Literal `padx/pady` off-scale (1,3,5,7,13,14,15,18,22,25,26,30,60) | 356 | 0 (sisa = area cetak) |
| Font off-scale (13/15/18) | 112 | 0 (sisa = print ternary/46/36) |
| Warna hex non-token (48) | 48 | 0 (seluruhnya token / tint / tinta cetak) |
| Label panjang tanpa wrap | ~137 | 0 (semua panjang sudah `auto_wrap`) |
| Test suite | 170 pass / 3 fail | 173 pass / 0 fail |

### Template terbersih (contoh gaya selanjutnya)
`master_data_view.py`, `procurement_view.py`, `accounting_ap_view.py`,
`accounting_ar_view.py`, `receipt_dialog.py` — dipakai sebagai acuan penulisan baru.

---

## 6. Aturan bagi Pengembang

1. Import hanya dari `desktop.design_system` (spacing, font, warna, builder, tombol,
   modal, paginasi) — bukan hardcode literal.
2. Gunakan `SP_*` untuk semua `padx/pady`.
3. Gunakan `ds_label(...)` dengan `kind` yang tepat; `auto_wrap=True` untuk teks panjang.
4. Semua modal baru: `StandardModal`.
5. Semua tombol: factory `create_btn_*`.
6. Semua tabel: `TablePaginator` + zebra striping.
7. Setelah mengubah UI, jalankan: `python -m py_compile desktop\*.py desktop\views\*.py`
   lalu `python -m pytest tests -q -x`.