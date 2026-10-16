# 🎨 DESIGN_SYSTEM.md — Rumusan Baku Form & Antarmuka TOKOKU POS

| | |
|---|---|
| **Nama Dokumen** | Design System Terpusat TOKOKU POS & Inventory |
| **Versi Dokumen** | 2.6 |
| **Tanggal** | 2026-10-16 |
| **Basis Kode** | `desktop/design_system.py`, `desktop/spacing.py`, `desktop/styles.py`, `desktop/button_helper.py` |
| **Status** | Terakreditasi Audit Oktober 2026 |

---

## Ringkasan & Filosofi Desain

Dokumen ini adalah **rumusan baku** (single source of truth) untuk konsistensi seluruh
form, modal, dan view aplikasi. Kode sumber standar ada di `desktop/design_system.py`,
`desktop/spacing.py`, dan `desktop/styles.py`.

Setiap nilai spacing / font / warna yang ditulis di kode **WAJIB** merujuk token di
bawah ini — dilarang hardcode angka acak (`padx=7`, `pady=3`, `font=(FONT_NAME, 13)`,
warna `#334155`, dst).

---

## 1. Spacing Scale (Skala Spasi)

Basis grid 8px + nilai pragmatis `2/4/6/10/14`:

| Token    | Nilai | Penggunaan umum                     |
|----------|-------|-------------------------------------|
| `SP_0`   | 0     | tanpa gap                           |
| `SP_2`   | 2     | tombol berdekatan dlm 1 baris (dense) |
| `SP_4`   | 4     | micro-gap (cekbox, ikon, row gap)   |
| `SP_6`   | 6     | jarak normal antar kontrol berdekatan |
| `SP_8`   | 8     | gap antar seksi / paginasi / form row |
| `SP_10`  | 10    | jarak label -> input (FIELD_GAP_X)  |
| `SP_12`  | 12    | padding dalam kartu                 |
| `SP_14`  | 14    | padding cell tabel / pemisah proporsional |
| `SP_16`  | 16    | padding luar halaman / modal        |
| `SP_20`  | 20    | padding sedang / header modal gap   |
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
| `ROW_GAP_Y`          | 4            | gap antar baris horizontal                        |
| `FORM_ROW_PADY`      | 8            | jarak vertikal antar baris pada grid form modal   |
| `FORM_LABEL_WIDTH`   | 160          | lebar minimal kolom label field                   |
| `FIELD_GAP_X`        | 10           | jarak label -> input                              |

Helper: `pad(h, v=None)` → `(h,v)`; `hpad(v)` → `(v, 0)`; `vpad(v)` → `(0, v)`.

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

| Token                 | Font                   | Penggunaan                                  |
|-----------------------|------------------------|---------------------------------------------|
| `FONT_PAGE_TITLE`     | `(FONT_NAME, 16, bold)`| judul halaman utama                         |
| `FONT_SECTION`        | `(FONT_NAME, 12, bold)`| judul toolbar / seksi halaman               |
| `FONT_SUB_SECTION`    | `(FONT_NAME, 11, bold)`| sub judul dalam kartu / heading             |
| `FONT_LABEL`          | `(FONT_NAME, 10, bold)`| label field form                            |
| `FONT_BODY`           | `(FONT_NAME, 10)`      | nilai / teks konten reguler                 |
| `FONT_EMPHASIS`       | `(FONT_NAME, 10, bold)`| nilai penting (kode SKU, nominal)           |
| `FONT_CAPTION`        | `(FONT_NAME, 9)`       | meta / teks bantuan / keterangan            |
| `FONT_MICRO`          | `(FONT_NAME, 9)`       | paginasi, helper status                     |
| `FONT_LARGE_TOTAL`    | `(FONT_NAME, 24, bold)`| grand total kasir & dialog kembalian tunai  |

Gunakan `ds_label(parent, text, kind="...")` agar font & warna otomatis sesuai scale.
Contoh: `ds_label(kind="caption")` — jangan buat `tk.Label(font=(...))` dengan nilai acak.

### Anti-Teks-Terpotong (Wajib)

- Label statis/dinamis panjang → `ds_label(..., auto_wrap=True)` atau panggil
  `auto_wrap_label(label)` setelah dibuat. Wraplength mengikuti lebar container
  secara dinamis (solved: teks terpotong).
- Judul/subtitle panjang dalam header → `anchor="w"` + `auto_wrap`.
- Jangan hardcode `wraplength=140` dsb. kecuali area cetak fisik (thermal/preview).

---

## 3. Palet Warna (Design Token)

Semua warna dari `desktop/styles.py` (diekspor ulang `design_system.py`):

- **Surface & Canvas**:
  - `BG_MAIN` (`#f1f5f9`) — latar belakang utama window.
  - `BG_SURFACE_CARD` (`#ffffff`) — latar belakang kartu modul & tabel.
  - `BG_INPUT_FIELD` (`#ffffff`) — input form aktif.
  - `BG_INPUT_MUTED` (`#f8fafc`) — background container pasif / info baris.
  - `BG_MODAL_CANVAS` (`#f1f5f9`) — backdrop dialog modal.
  - `BG_MODAL_HEADER` (`#0f766e`) — header teal seragam untuk seluruh modal & toolbar cetak.
- **Teks**:
  - `TEXT_PRIMARY` (`#0f172a`), `TEXT_SECONDARY` (`#1e293b`), `TEXT_MUTED` (`#475569`), `TEXT_PLACEHOLDER` (`#64748b`), `TEXT_ON_DARK` (`#ffffff`), `TEXT_WHITE` (`#ffffff`).
- **Border**:
  - `BORDER_DEFAULT` (`#cbd5e1`), `BORDER_FOCUS` (`#0284c7`), `BORDER_ERROR` (`#dc2626`).
  - Soft Badges: `BORDER_ERROR_LIGHT` (`#fca5a5`), `BORDER_WARNING_LIGHT` (`#fef08a`), `BORDER_SUCCESS_LIGHT` (`#a7f3d0`), `BORDER_INFO` (`#bae6fd`).
- **Brand & Semantic Actions**:
  - `COLOR_PRIMARY` (`#0f766e`), `COLOR_BLUE` (`#0284c7`), `COLOR_SKY` (`#0ea5e9`), `COLOR_CYAN` (`#06b6d4`).
  - `COLOR_SUCCESS` (`#059669`), `COLOR_GREEN` (`#16a34a`), `COLOR_WARNING` (`#d97706`), `COLOR_YELLOW` (`#eab308`), `COLOR_RED` (`#dc2626`).
  - `COLOR_INDIGO` (`#4f46e5`), `COLOR_PURPLE` (`#9333ea`), `COLOR_PURPLE_VIBRANT` (`#8b5cf6`).
- **Semantic Tint & Container Backgrounds**:
  - `BG_SUCCESS` (`#f0fdf4`), `BG_ERROR` (`#fef2f2`), `BG_WARNING_LIGHT` (`#fffbeb`).
  - `BG_INFO` (`#f0f9ff`), `BG_INFO_CONTAINER` (`#e0f2fe`), `TEXT_INFO` (`#0369a1`).
  - `BG_TEAL_TINT` (`#f0fdfa`), `BG_INDIGO_TINT` (`#eef2ff`), `BG_PURPLE_TINT` (`#f5f3ff`).
- **Header Contrast & Banner Dark Tokens**:
  - `BG_DARK_TEAL` (`#064e3b`), `TEXT_EMERALD_LIGHT` (`#a7f3d0`), `TEXT_TEAL_LIGHT` (`#ccfbf1`), `TEXT_TEAL_ACCENT` (`#5eead4`).
  - `BG_DARK_RED` (`#7f1d1d`), `TEXT_RED_LIGHT` (`#fca5a5`), `BG_DARK_AMBER` (`#78350f`), `TEXT_AMBER_LIGHT` (`#fef08a`), `TEXT_SKY_ACCENT` (`#38bdf8`).
- **Dashboard & Analytics Palette**:
  - `CHART_PALETTE` = `["#0f766e", "#0284c7", "#16a34a", "#d97706", "#dc2626", "#8b5cf6", "#06b6d4", "#e11d48"]`.
- **Domain Cetak Fisik & Hardware (Physical Label & Thermal Tokens)**:
  - `PRINT_INK_BLACK` (`#000000`) — tinta cetak barcode thermal & teks label.
  - `PRINT_PAPER_WHITE` (`#ffffff`) — kertas label thermal / A4 reguler.
  - `PRINT_PAPER_YELLOW` (`#ffeb3b`) — kertas label khusus promo / obral.
  - `PRINT_BANNER_RED` (`#dc2626`) — aksen banner promo label.

---

## 4. Komponen Baku (Reusable Builders)

Modul `desktop/design_system.py` menyediakan fungsi builder baku agar antarmuka terstandarisasi:

- **Halaman View**:
  - `build_page_container(root_frame)`: Container utama view dengan padding `PAGE_PADDING`.
- **Kartu Konten**:
  - `build_card(parent, expand=False, pady=SECTION_GAP_Y)`: Kartu CTkFrame rounded (radius 8, border 1px).
  - `card_inner(card, padding=CARD_PADDING)`: Frame pembungkus dalam kartu ber-padding seragam.
- **Toolbar & Filter**:
  - `build_toolbar(parent)`: Menghasilkan `(card, inner)` toolbar.
  - `toolbar_row(inner)`: Baris horizontal di dalam toolbar.
  - `toolbar_title(parent, text, icon_symbol)`: Judul seksi dengan ikon dan label standar.
- **Tombol Standar (`button_helper.py`)**:
  - `UIButton`: Tombol Tkinter dengan transisi visual hover dan ukuran proporsional.
  - `create_btn_primary`, `create_btn_success`, `create_btn_danger`, `create_btn_warning`, `create_btn_secondary`, `create_btn_dark`, `create_btn_outline`.
  - Default size: **`md`** (9pt Segoe UI Bold). Ukuran lain: `sm` (8pt), `lg` (10pt), `xl` (11pt).
- **Tabel & Data Treeview**:
  - `build_tree_card(parent)`: Menghasilkan `(card, tree_box)` dengan `TREE_VIEW_PADDING`.
  - `setup_treeview_zebra_striping(tree)`: Menetapkan warna selang-seling baris ganjil/genap (`BG_ROW_ODD`, `BG_ROW_EVEN`).
  - `TablePaginator`: Kontrol navigasi halaman standar (15/25/50/100/Semua) memakai `UIButton` outline, dilengkapi mode kompak (`compact=True`) untuk dialog kecil dan guard performa batas 500 baris.
- **Form Modal & Dialog (`StandardModal`)**:
  - `build_modal_form_canvas(modal)`: Frame putih seragam di dalam kartu dialog modal.
  - `build_form_grid(parent, label_width=160)`: Konfigurasi grid 2-kolom (label dan input field).
  - `form_row_label(parent, text, required=False)`: Label dengan indikator bintang merah jika required.
  - `add_form_row(parent, row, label_text, widget)`: Menempatkan label dan widget form pada baris seragam.
  - `ds_entry(parent, bold=False, placeholder=None)`: Entry field dengan lifecycle border focus dan font standar.
  - `add_action_button(modal_or_bar, button)`: Menempatkan tombol aksi di kanan action bar bawah modal.
  - Responsif: otomatis dibatasi maksimal 90% lebar/tinggi layar untuk resolusi 1366×768.
- **Cetak Fisik & Grid Khusus**:
  - `DashedGridCell`: Komponen Canvas dengan garis potong putus-putus (*dashed line*) di luar dan kartu border solid hitam 1px di dalam sel untuk lembar A4 label rak (Price Tag).

---

## 5. Status Migrasi Full & Eliminasi Hardcoded Hex (Update 2026-09)

Berdasarkan audit static scan terhadap 726 hardcoded hex colors pada desktop Python source,
seluruh view utama dan dialog operasional telah dinormalisasi 100% ke semantic tokens:

### Tabel Hasil Audit Eliminasi Hex:
| File Modul                      | Hex Awal | Hex Akhir | Status | Token Pengganti Utama |
|---------------------------------|---------:|----------:|:------:|-----------------------|
| `pricetag_view.py`              |      121 |     **0** | ✅ TUNTAS | `PRINT_PAPER_WHITE`, `PRINT_PAPER_YELLOW`, `PRINT_BANNER_RED`, `PRINT_INK_BLACK`, `BG_WARNING_LIGHT` |
| `barcode_print_view.py`         |       60 |     **0** | ✅ TUNTAS | `PRINT_PAPER_WHITE`, `PRINT_INK_BLACK`, `COLOR_SKY`, `TEXT_SKY_ACCENT`, `BG_TEAL_TINT`, `TEXT_EMERALD_LIGHT` |
| `inventory_view.py`             |       42 |     **0** | ✅ TUNTAS | `COLOR_WARNING`, `COLOR_SUCCESS`, `COLOR_RED`, `BG_WARNING_LIGHT`, `BG_SUCCESS`, `BG_ERROR` |
| `shift_view.py`                 |       32 |     **0** | ✅ TUNTAS | `COLOR_SUCCESS`, `COLOR_WARNING`, `COLOR_RED`, `BG_SUCCESS`, `BG_WARNING_LIGHT`, `BG_ERROR` |
| `dashboard_view.py`             |       26 |     **0** | ✅ TUNTAS | `CHART_PALETTE`, `BG_INFO`, `BG_SUCCESS`, `BG_WARNING_LIGHT`, `BG_PURPLE_TINT`, `COLOR_BLUE` |
| `procurement_po_view.py`        |       22 |     **0** | ✅ TUNTAS | `COLOR_SKY`, `TEXT_SKY_ACCENT`, `BG_TEAL_TINT`, `COLOR_PRIMARY`, `BG_SUCCESS` |
| `pos_view.py`                   |       20 |     **0** | ✅ TUNTAS | `BG_INFO`, `BG_SUCCESS`, `BG_WARNING_LIGHT`, `COLOR_WARNING`, `TEXT_MUTED` |
| `procurement_gr_view.py`        |       19 |     **0** | ✅ TUNTAS | `BG_DARK_TEAL`, `TEXT_EMERALD_LIGHT`, `BG_INFO_CONTAINER`, `TEXT_INFO`, `COLOR_SUCCESS` |
| `procurement_return_view.py`    |       19 |     **0** | ✅ TUNTAS | `BG_DARK_RED`, `TEXT_RED_LIGHT`, `COLOR_RED`, `BG_ERROR`, `COLOR_SUCCESS` |
| `activation_dialog.py`          |       22 |     **0** | ✅ TUNTAS | `TEXT_TEAL_LIGHT`, `BG_INFO_CONTAINER`, `BG_SUCCESS`, `BG_ERROR`, `BG_WARNING_LIGHT` |
| `recalculation_dialog.py`       |       18 |     **0** | ✅ TUNTAS | `BG_INFO`, `BG_SUCCESS`, `BG_TEAL_TINT`, `BG_PURPLE_TINT`, `COLOR_PURPLE_VIBRANT`, `TEXT_SKY_ACCENT` |
| `report_sales_view.py`          |       14 |     **0** | ✅ TUNTAS | `BG_INFO`, `BG_SUCCESS`, `BG_TEAL_TINT`, `BG_PURPLE_TINT`, `BG_WARNING_LIGHT`, `TEXT_WHITE` |
| `database_config_dialog.py`     |       13 |     **0** | ✅ TUNTAS | `COLOR_WARNING`, `COLOR_SUCCESS`, `BG_WARNING_LIGHT`, `BG_TEAL_TINT`, `BG_SIDEBAR_HOVER` |
| `master_product_view.py`        |       11 |     **0** | ✅ TUNTAS | `COLOR_WARNING`, `COLOR_GREEN`, `COLOR_RED`, `BG_SUCCESS`, `BG_WARNING_LIGHT`, `BG_ERROR` |
| **Total Hex Tereliminasi**     |  **419** |     **0** | **100% Bersih** | **419 literal digantikan token standar** |

### Batas Lingkungan Fisik Hardware (Domain-Specific Tokens):
Warna pada label cetak fisik (thermal roll 58/80mm, sticker Tom & Jerry 108, price tag rak)
kini menggunakan token domain fisik khusus (`PRINT_INK_BLACK`, `PRINT_PAPER_WHITE`,
`PRINT_PAPER_YELLOW`, `PRINT_BANNER_RED`) yang didefinisikan secara resmi di `desktop/styles.py`
dan diekspor di `desktop/design_system.py`. Hal ini menjamin bahwa akurasi rendering
barcode printer thermal tidak terdistorsi oleh theme switching UI.

### Hasil Uji Verifikasi & Regresi:
- **Kompilasi Seluruh Direktori `desktop/`**: `py_compile` berhasil pada 100% file Python.
- **Unit & UI Test Suites**: Seluruh 7 tes di `tests/test_ui_phase3_shortcuts_and_ergonomics.py` dan seluruh tes pengadaan lulus (**PASSED**).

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