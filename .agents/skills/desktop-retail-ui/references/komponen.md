# Komponen bersama

Buat sekali di `ui/components/`, pakai di semua layar.

| Komponen | Aturan |
|---|---|
| AppDialog | Judul di title bar saja. Footer: Batal di kiri aksi utama, rata kanan. Esc menutup, Enter aksi utama (kecuali di teks multibaris). Tinggi mengikuti isi, maksimal 90% monitor aktif, footer selalu terlihat. Fokus awal di field pertama. |
| AppButton | Tinggi 32/40/48. Varian primary, secondary (latar putih, tepi lewat Frame 1px), ghost, destructive. Fokus terlihat. Loading: disabled dan teks proses. |
| FormField | Label di atas, jarak 4px. Input 40px (POS 48px), padding dalam 12px. Error di bawah. Antar field 16px. Field wajib ditandai, kecuali login. |
| AppCombobox | Readonly bila tidak boleh diketik, tanpa sorotan sisa, lebar mengikuti isi. |
| MoneyInput | Rata kanan, pemisah ribuan otomatis, simpan sebagai Decimal. |
| Checkbox/Radio | Latar sama dengan induk, label bisa diklik. |
| DataTable | `ttk.Treeview`. Teks kiri, angka kanan, header ikut perataan. Tinggi baris minimal 32px. Sort, pagination, empty, loading, error. Aksi baris lewat toolbar atau klik kanan. |
| EmptyState | Satu kalimat dan satu aksi. Bedakan "belum ada data" dan "tidak ditemukan". |
| Toast/Alert | Sukses hilang 4 detik. Error tetap sampai ditutup. |
| Scrollable | Muncul hanya bila perlu, maksimal satu per area. |

## Pola layar
- Daftar: judul dan aksi utama, search dan filter, tabel, pagination.
- Form: section berjudul, dua kolom, field panjang selebar penuh.
- Pengaturan dengan pratinjau: form di kiri, pratinjau di kanan, keduanya setinggi dialog.
- Dashboard: maksimal 4 angka utama (24–32px), pintasan mengikuti `FEATURE_REGISTRY` dan hak akses.
- Login: Username, Kata Sandi/PIN (tersembunyi), tombol Masuk selebar form. Tanpa tanda *.

## Aksi berbahaya
Konfirmasi menyebut objek dan akibat. Tombol default pada konfirmasi adalah Batal.

## Tambahan proyek
- Input tanggal memakai format yang diterima kode (`YYYY-MM-DD`) dengan tombol pilih tanggal. Teks tampilan memakai `26 Des 2026`.
- Tabel memakai zebra striping yang sudah ada.

