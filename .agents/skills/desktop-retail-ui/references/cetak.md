# Cetak (`receipt_*`, `barcode_print_view.py`, `pricetag_view.py`, `thermal_printer.py`)

| Media | Format yang ada di kode |
|---|---|
| Struk thermal | 58mm 32 kolom; 80mm 42 atau 48 kolom |
| Label | TSPL, label rak die-cut 70 x 35 mm |
| Kertas | A4 grid label dan dokumen |

## Aturan (WAJIB)
- Jangan ubah lebar kolom, perintah TSPL, ukuran label, atau margin tanpa diminta. Perubahan tampilan layar tidak boleh mengubah hasil cetak.
- Urutan layar: pilih data → format kertas → printer → pratinjau → cetak.
- Printer dan kertas tidak cocok: tampilkan peringatan sebelum mencetak.
- Pratinjau mengikuti format terpilih, monospace untuk struk, dan mengisi tinggi yang tersedia.
- Jumlah label atau halaman terlihat sebelum mencetak. Jumlah besar meminta konfirmasi.
- Sediakan cetak uji satu baris untuk label.
- Cetak berjalan di latar, tombol disabled, hasil berhasil atau gagal ditampilkan dengan nama printer.
- Gagal cetak tidak membatalkan transaksi atau dokumen, sediakan cetak ulang.
- Uji pada printer fisik. Pratinjau saja belum cukup, tandai "Belum diuji".
