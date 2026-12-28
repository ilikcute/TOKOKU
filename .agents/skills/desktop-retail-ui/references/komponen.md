# Komponen bersama

Pakai yang sudah ada. Jangan membuat `desktop/ui/` atau kelas baru dengan fungsi yang sama. Nama di tabel "Aturan" adalah konsep, kelas nyatanya di kolom kedua.

| Konsep | Di kode | Aturan |
|---|---|---|
| Dialog | `StandardModal`, `ModalCardFrame` (`views/modal_helper.py`) | Judul di title bar saja (`show_header=False`). Batal di kiri aksi utama. Esc menutup, Enter aksi utama. Tinggi maksimal 90% layar, footer terlihat. |
| Tombol | `UIButton`, `create_btn_*` (`views/button_helper.py`) | Ukuran dan varian dari `BUTTON_SIZES`, `BUTTON_VARIANTS`. Fokus terlihat, disabled saat proses. |
| Tabel | `ttk.Treeview` + `setup_data_table` / `create_scrolled_treeview` (`views/table_helper.py`) | Teks kiri, angka kanan, zebra yang ada, kolom tidak terpotong. |
| Paginasi | `TablePaginator` (`views/pagination_helper.py`) | Untuk data panjang. |
| Memuat, kosong, gagal, offline | `LoadingOverlay`, `PageStateOverlay` (`widgets/loading_overlay.py`); `get_tree_state_overlay(tree)` | Jangan membuat empty state sendiri. |
| Latar belakang | `run_in_background` (`api_client.py`) dengan `channel` | Widget disentuh hanya di `on_done`/`on_error`. |
| Timer | `safe_after` (`styles.py`) | Ganti `after` pada view yang bisa ditutup. |
| Debounce, KPI | `SearchDebounceMixin`, `KPICardMixin` (`views/view_mixins.py`) | Pakai sebelum menulis yang baru. |
| Form, label | helper di `design_system.py` (`create_text_input`, `auto_wrap_label`, `ds_search_entry`) | Label di atas, error di bawah field. |

Signature dibaca dari file sumber sebelum dipakai.

## Contoh
```python
# Salah: gaya sendiri
tk.Button(f, text="Simpan", bg="#15803d", fg="white", relief="solid")
# Benar
create_btn_primary(f, "Simpan", command=self._save, size="md")
```
```python
# Salah: memblokir UI
rows = api_client.get_stores()
# Benar
run_in_background(lambda: api_client.get_stores(),
                  on_done=self._render, on_error=self._show_error, root=self)
```
```python
# Salah: pita header berwarna
StandardModal(self, title="Profil Toko", show_header=True)
# Benar
StandardModal(self, title="Profil Toko", width=720, height=600)
```

## CustomTkinter yang sudah ada
Banyak view masih memakai CTk. Biarkan widgetnya, jangan migrasi atau membungkusnya. Saat layar itu dirapikan, warnanya diambil dari token `styles.py`, spasi dari `spacing.py`, radius dari `RADIUS_*`. Widget baru memakai tk/ttk atau helper.

## Pola layar
- Daftar: judul dan aksi utama, search dan filter, tabel, pagination.
- Form: section berjudul, dua kolom, field panjang selebar penuh.
- Pengaturan dengan pratinjau: form di kiri, pratinjau di kanan, keduanya setinggi dialog.
- Dashboard: semua kartu yang ada dipertahankan, angka 24–32px, disusun dalam grid (misalnya 4 per baris). Pintasan mengikuti `DASHBOARD_QUICK_ACTIONS` dan hak akses.
- Login: Username, Kata Sandi/PIN (tersembunyi), tombol Masuk selebar form. Tanpa tanda *.

## Aksi berbahaya
Konfirmasi menyebut objek dan akibat. Tombol default pada konfirmasi adalah Batal.

## Tambahan proyek
- Input tanggal memakai format yang diterima kode (`YYYY-MM-DD`) dengan tombol pilih tanggal. Teks tampilan memakai `26 Des 2026`.
- Tabel memakai zebra striping yang sudah ada.


## Tab
Dua mekanisme yang ada: `create_tab_button` + `set_tab_button_state` (`views/button_helper.py`) dan `ttk.Notebook` (style `TNotebook.Tab` di `styles.py`). Ubah gayanya di dua sumber itu, bukan per layar.

| State | Teks | Latar | Penanda |
|---|---|---|---|
| Aktif | `COLOR_PRIMARY`, bold | `BG_SURFACE_CARD` | garis bawah 2px `COLOR_PRIMARY` |
| Tidak aktif | `TEXT_SECONDARY`, regular | `BG_MAIN` | tanpa garis |
| Hover (tidak aktif) | `TEXT_PRIMARY` | `COLOR_PRIMARY_SOFT` | tanpa garis |
| Disabled | `TEXT_MUTED` | `BG_MAIN` | kursor biasa |

- Tab aktif tidak memakai blok warna penuh agar tidak bersaing dengan tombol primary.
- Tombol tab: garis bawah berupa `Frame` 2px. Ruang garis tetap ada saat tidak aktif agar tata letak tidak bergeser.
- `ttk.Notebook`: bila tema tidak mendukung garis bawah, cukup latar, warna, dan bold. Padding tab aktif dan tidak aktif sama.
- Tinggi sekitar 40px, padding horizontal 16px, deretan tab menempel pada isinya dengan garis `BORDER_DEFAULT`.
- Fokus keyboard terlihat. `Ctrl+Tab` berpindah tab (`enable_traversal()` untuk Notebook).
- Tab tanpa izin mengikuti perilaku yang sudah ada. Jangan menambah, menghapus, atau mengurutkan ulang tab.
- Berpindah tab tidak menghapus isian atau filter.

## Input dengan tombol (Browse, Pilih, Cari)
- Susunan: label di atas, lalu input (`expand`) dan tombol dalam satu baris, jarak 8px.
- Tinggi input dan tombol sama (40px), rata atas dan bawah. Verifikasi dengan `winfo_height()`.
- Hanya satu bingkai fokus. Untuk `create_text_input`, ring digambar oleh `wrap`; `Entry` di dalamnya tidak boleh punya ring sendiri, termasuk dari `install_global_keyboard_focus_ring`.
- Tombol memakai `create_bordered_button` varian secondary, label jelas: "Pilih Folder…" atau "Pilih File…".
- Path panjang: tampilkan bagian akhirnya (`xview_moveto(1)`) saat tidak diketik.

## Toolbar dengan banyak tombol
- Jarak 8px antar tombol dalam satu kelompok, 24px antar kelompok. Tombol tidak boleh menempel.
- Tiga kelompok:
  1. Kiri: aksi utama (Tambah), satu-satunya primary.
  2. Setelahnya: aksi baris terpilih (Edit, detail, riwayat, Hapus). Disabled bila belum ada baris terpilih. Hapus paling ujung kelompok.
  3. Rata kanan: aksi data (Impor, Ekspor, Sinkron).
- Hapus di toolbar: latar putih, teks dan tepi `COLOR_DANGER`. Merah solid hanya di dialog konfirmasi. Buat varian di `button_helper.py`, bukan warna per layar.
- Ukuran sama untuk semua tombol, tinggi 40px, padding horizontal 16px.
- Lebar tidak cukup: bungkus kelompok aksi data ke baris kedua. Tombol tidak boleh terpotong.
- Menu "Lainnya" hanya dengan persetujuan user, karena menyembunyikan aksi. Semua aksi, izin, dan shortcut dipertahankan.

Implementasi jarak: jangan memakai `padx=0` antar tombol. Dengan `side="left"` pakai `padx=(0, SP_8)`; dengan `side="right"` pakai `padx=(SP_8, 0)`. Contoh yang benar: toolbar pengguna di `rbac_dialog.py`. Cari semua layar dengan pola yang sama (`grep "padx=0"`), jangan hanya layar yang disebut bila user meminta perbaikan menyeluruh.

## Header layar daftar (seragam di semua layar)
Buat satu helper bersama dan pakai di semua layar daftar. Layar hanya mengirim daftar aksi dan filter.

```
Baris 1  [Tambah X]  24px  [Edit] [aksi khusus] [Hapus]  ......  [Impor] [Ekspor Excel] [Sinkron]
Baris 2  Cari [....]  Filter [..]  Filter [..]  [Reset]  info urutan  ......  Menampilkan N dari M X
```

- Posisi tetap: aksi tambah dan baris di kiri, aksi data di kanan. Layar tanpa aksi data membiarkan kanan kosong.
- Label: "Tambah <Objek>", "Edit", "Hapus", tanpa mengulang nama objek pada Edit dan Hapus. Aksi khusus tetap memakai namanya.
- **Judul:** nama layar hanya di breadcrumb topbar. Tidak ada judul kedua di atas toolbar.
- **Segarkan:** hanya "Segarkan [F5]" di topbar. Tombol Segarkan di toolbar dihapus (disetujui user), setelah dipastikan F5 memanggil pemuatan yang sama. Bila tombol itu melakukan hal tambahan, pindahkan perilakunya ke `load_data()`.
- Tinggi semua kontrol, termasuk input, combobox, dan Reset: 40px.
- Lebar combobox dan input mengikuti teks terpanjang. Placeholder tidak terpotong.
- Penghitung: "Menampilkan N dari M <objek>", warna `TEXT_SECONDARY`.
- Satu bingkai panel yang sama di semua layar (`BORDER_DEFAULT`, padding 16px).
- Topbar: "Menu Utama" dan "Kiosk" memakai secondary, agar primary hanya "Tambah".

## Berlaku di luar menu Master
- **Layar daftar** (termasuk isi tab): helper header yang sama.
- **Laporan:** filter periode dan tombol Tampilkan tetap, aksi ekspor/cetak di kanan (laporan.md).
- **Layar proses** (POS, tutup periode, shift, absensi) dan **dialog**: hanya tinggi kontrol, jarak, label, dan judul tunggal. Jangan dipaksa memakai header daftar.
- **Segarkan:** hapus hanya bila terbukti sama dengan F5. Di layar bertab, F5 harus memuat ulang tab aktif; bila belum, pertahankan tombolnya atau perbaiki dulu `load_data()`.
- **Judul:** hapus hanya judul yang mengulang breadcrumb. Judul bagian dalam layar tetap.

## Tombol Tampilkan (filter)
- **Label:** selalu `"Tampilkan"` (bukan `"Filter"` atau `"Terapkan"`, kecuali aksi isi qty massal non-filter).
- **Ukuran seragam:** tinggi `40px` (`INPUT_HEIGHT_MD`), padding horizontal `16px` (`SP_16`), `size="md"`, lebar otomatis mengikuti teks (`winfo_reqwidth()` + tepi border 2px bila berbingkai) — **tidak boleh terpotong** dan tidak boleh memakai lebar paksa yang lebih kecil dari teks.
- **Jarak:** `8px` (`SP_8`) terhadap tombol filter berdampingan (`Reset`, `Hari Ini`) dan kontrol filter sebelumnya (atau `16px` setelah kelompok rentang tanggal pada laporan).
- **Varian** (mengikuti aturan *Satu primary per konteks*):
  - **`secondary`** pada layar daftar/operasional yang sudah memiliki tombol `primary` di layar yang sama (misal `Tambah`, `Ajukan Baru`, `Catat Pembayaran`, `Cetak ID Card QR`, `Buka Shift`).
  - **`primary`** pada layar laporan read-only (`report_*_view.py`) di mana `"Tampilkan"` adalah satu-satunya aksi `primary` di panel filter; tombol ekspor, cetak, dan rincian memakai `secondary`/`outline`.
- **Komponen:** gunakan `pack_filter_control(..., ds_filter_button, ...)` pada baris filter daftar/operasional, atau `make_toolbar_button(..., create_btn_primary/secondary, height=INPUT_HEIGHT_MD, padx=SP_16, size="md")` pada baris filter laporan.

## Dialog form pendek (sampai 5 field)
- Satu kolom, label di atas input, lebar input penuh, antar field 16px.
- Tinggi dialog mengikuti isi (maksimal 90% layar), tidak ada ruang kosong di atas footer selain padding 24px. Jangan memakai `height` tetap yang lebih besar dari isi.
- Uang: awalan "Rp", pemisah ribuan saat diketik, dibaca kembali dengan `parse_rupiah_input` (`desktop/locale_id.py`).
- Nilai yang ditentukan sistem (station) tampil sebagai teks. Jadikan input hanya bila memang boleh diubah.
- Combobox dan input memakai tinggi dan tebal tepi yang sama.

## Pagination (satu bentuk untuk semua layar)
Hanya `TablePaginator` (`views/pagination_helper.py`). Perbaiki di komponen itu, bukan per layar.
- Susunan: kiri "Menampilkan 1-25 dari 15.218 data"; kanan "Baris/Hal [25]", lalu « ‹ "Hal 1 / 609" › ».
- Tombol simbol, lebar sama 40px, tinggi 40px, jarak 8px, dengan tooltip. Tidak ada campuran "Awal/Prev/Next/Akhir".
- Mode `compact` hanya menyembunyikan "Baris/Hal" di panel sempit. Bentuk tombol tidak berubah.
- Angka memakai titik ribuan. "(25 baris/hal)" tidak diulang di teks info.
- Tidak ada penghitung kedua ("Total: N") bila sudah ada di pagination.
- Pagination menempel di bawah tabel dan selalu terlihat.

## Input tanggal
- Satu kesatuan: input + tombol kalender, jarak 8px, tinggi sama 40px. Tombol "Pilih" atau ikon kalender, sama di semua layar, membuka `DatePickerModal`.
- Rentang: [dari][kalender] s/d [sampai][kalender]. Preset (Bulan Ini, Bulan Lalu) di kelompok terpisah, jarak 24px.
- Buat sebagai satu helper bersama. Format nilai yang dibaca kode tidak diubah.

## Panel pratinjau dan cetak kartu (`employee_id_card_view.py`)
- Judul Title Case. Label "Orientasi" dan "Kertas" sama lebar, combobox rata, jarak antar baris 8px, tinggi 40px.
- Kartu pratinjau di tengah, jarak 16px ke kontrol atas dan tombol bawah.
- Tombol: "Unggah Foto" dan "Hapus" jarak 8px; "Cetak Kartu Ini" satu-satunya primary; semua 40px.
- Desain kartu (warna, ukuran, isi) adalah hasil cetak: jangan diubah tanpa persetujuan.

## Header aplikasi (`main_window.py`)
Semua informasi dan aksi yang ada dipertahankan.

Tiga zona, tinggi 72px, padding 8px 16px, semuanya rata tengah vertikal:

| Zona | Isi | Gaya |
|---|---|---|
| Kiri (melebar) | Nama toko; alamat dan telepon satu baris | Nama 16 bold `TEXT_PRIMARY`; alamat 12 `TEXT_SECONDARY`, dipotong dengan tooltip bila sempit |
| Tengah | Jam dan tanggal | Jam 20 bold, tanggal 12; format `09.46.35 WIB`, `28 Des 2026` |
| Kanan | Baris 1: Cabang (label + combobox), tombol "Siaga [Ctrl+L]". Baris 2: pengguna, station dan mode, shift, lisensi | Jarak 8px |

- Tombol Siaga bergaya tombol secondary 32px, bukan badge kuning.
- Status baris 2 berupa badge 24px sejajar, jarak 8px. Netral untuk pengguna dan lisensi. Warna hanya menurut kondisi: shift belum buka = warning, offline = warning, gangguan = error.
- Combobox cabang cukup lebar untuk nama terpanjang.
- Format jam sama dengan "Diperbarui" di topbar.
- Topbar 48px: breadcrumb di kiri, "Segarkan [F5]" dan "Kiosk [F11]" secondary di kanan.
- Lebar 1366px skala 125%: tidak ada yang bertumpuk atau terpotong.

## Indikator loading (`widgets/loading_overlay.py`, `_on_global_ui_busy`)
Pakai `LoadingOverlay` yang ada. Ganti indikator kecil di topbar dengan kartu di tengah.
- Kartu di tengah **jendela aktif** (termasuk jendela laporan), bukan di tengah monitor. Lebar 360px, padding 24px, tepi `BORDER_CONTROL` dengan ring luar tipis `BORDER_DEFAULT`.
- Kartu **mengambang di atas tampilan asli** (bukan tirai blank solid yang menyembunyikan tabel/filter) agar pengguna tidak mengira program macet/kosong.
- Judul 16 bold `TEXT_PRIMARY`, keterangan 14 `TEXT_SECONDARY`, progressbar 312x8px `COLOR_PRIMARY`. Tanpa warna khusus lain; gagal ditampilkan lewat `PageStateOverlay`.
- Muncul setelah proses 400ms; sekali muncul tampil minimal 500ms agar tidak berkedip.
- **Menutup layar:** buka halaman, muat laporan, simpan, ekspor, cetak, sinkron.
- **Tidak menutup layar:** pencarian saat mengetik, scan barcode dan aksi kasir, pindah halaman tabel, penyegaran otomatis. Cukup status di dekat tabel. Fokus tidak boleh berpindah.
- Judul menyebut prosesnya ("Menyimpan data..."). Proses lama punya tombol Batal hanya bila benar-benar bisa dibatalkan.
- Selalu hilang saat sukses, gagal, maupun jendela ditutup. Proses tetap di thread latar agar animasi berjalan.
