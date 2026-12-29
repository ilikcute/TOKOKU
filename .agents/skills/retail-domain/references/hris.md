# HRIS

Sumber: `routers/attendance_router.py` (absensi, jadwal, cuti, lembur), ID card.

## Aturan (WAJIB)
- Waktu absensi dari server. Scan ganda tidak membuat catatan ganda.
- Absensi manual: berizin, beralasan, tercatat siapa yang mengisi.
- Cuti dan lembur: pengaju tidak menyetujui sendiri (verifikasi di kode). Kuota cuti tidak boleh minus tanpa persetujuan.
- Salin jadwal dan hapus massal menampilkan dampaknya dulu.
- Data karyawan tidak dihapus permanen; dinonaktifkan.
- Data pribadi mengikuti izin, termasuk ekspor.
- Payroll belum ada. Jangan dibuat tanpa diminta.

## Belum diputuskan pemilik
Toleransi terlambat, jenis dan kuota cuti, aturan lembur.
