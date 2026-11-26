"""
Generator 10 Video Tutorial Lengkap Aplikasi Desktop TOKOKU POS per Kelompok Menu.
Penggunaan:
  python tools/record_tutorials.py --only 01_aplikasi   # rekam 1 sampel modul dulu
  python tools/record_tutorials.py                      # rekam seluruh 10 modul + panduan
"""

from __future__ import annotations

import argparse
import os
import socket
import sys
import threading
import time
from pathlib import Path

PROJECT_ROOT = Path(__file__).resolve().parent.parent
if str(PROJECT_ROOT) not in sys.path:
    sys.path.insert(0, str(PROJECT_ROOT))


def _find_free_port() -> int:
    with socket.socket(socket.AF_INET, socket.SOCK_STREAM) as s:
        s.bind(("127.0.0.1", 0))
        return int(s.getsockname()[1])


def _collect_all_toplevels(root) -> list:
    import tkinter as tk
    from desktop.styles import is_widget_alive

    found = []
    for ch in list(root.winfo_children()):
        if isinstance(ch, tk.Toplevel) and is_widget_alive(ch):
            found.append(ch)
        if is_widget_alive(ch):
            found.extend(_collect_all_toplevels(ch))
    return found


def _close_extra_windows(win):
    from desktop.styles import is_widget_alive

    if hasattr(win, "_open_report_windows"):
        for w in list(win._open_report_windows.values()):
            if is_widget_alive(w):
                try:
                    w.destroy()
                except Exception:
                    pass
        win._open_report_windows.clear()

    for ch in reversed(_collect_all_toplevels(win)):
        if is_widget_alive(ch):
            try:
                ch.destroy()
            except Exception:
                pass
    try:
        win.is_standby_active = False
    except Exception:
        pass
    try:
        if getattr(win, "is_kiosk_mode", False):
            win.exit_kiosk_mode()
    except Exception:
        pass


def _find_first_toplevel(win):
    tops = [c for c in _collect_all_toplevels(win) if c.winfo_ismapped()]
    return tops[-1] if tops else None


def _start_isolated_server(db_path: str) -> tuple[int, threading.Thread]:
    import uvicorn
    from main import app

    port = _find_free_port()
    config = uvicorn.Config(app, host="127.0.0.1", port=port, log_level="warning")
    server = uvicorn.Server(config)
    t = threading.Thread(target=server.run, daemon=True, name="TutorialUvicornServer")
    t.start()

    import requests

    for _ in range(60):
        try:
            r = requests.get(f"http://127.0.0.1:{port}/api/health", timeout=0.5)
            if r.status_code == 200:
                break
        except Exception:
            time.sleep(0.15)
    return port, server


def _launch_main_window(port: int):
    import tkinter.messagebox as mb
    import desktop.config as d_cfg
    from desktop.api_client import api_client

    # Jaga station_config.json & cegah kebocoran token/HWID/kredensial lokal di layar tutorial
    d_cfg.save_client_config = lambda *a, **kw: True
    d_cfg.client_config["server_url"] = f"http://127.0.0.1:{port}"
    d_cfg.client_config["idle_timeout_seconds"] = 0
    d_cfg.client_config["store_id"] = 1
    d_cfg.client_config["telegram_bot_token"] = ""
    d_cfg.client_config["telegram_chat_ids"] = []
    api_client.base_url = f"http://127.0.0.1:{port}"

    # Sanitasi info lisensi/HWID & config sensitif (.env/token) agar tidak tampil di video tutorial
    import desktop.license_core as lic_core
    import desktop.secrets_store as sec_store
    import desktop.views.activation_dialog as act_dlg
    import desktop.views.database_config_dialog as db_cfg_dlg
    demo_lic = {
        "status": "TRIAL", "days_remaining": 30, "hwid": "HW-DEMO-0001",
        "serial": "", "customer_name": "TOKOKU NUSANTARA", "phone": "024-3551234",
    }
    lic_core.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    lic_core.check_license_status = lambda: dict(demo_lic)
    lic_core.read_license_backup = lambda: None
    act_dlg.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    act_dlg.check_license_status = lambda: dict(demo_lic)
    act_dlg.read_license_backup = lambda: None
    sec_store.load_encrypted_token = lambda: ""
    db_cfg_dlg.read_env_db_config = lambda: {
        "host": "127.0.0.1", "port": 3306, "database": "pos_inventory_demo",
        "user": "tokoku_demo", "password": "",
    }
    db_cfg_dlg.read_raw_env_db_url = lambda: "mysql+pymysql://tokoku_demo@127.0.0.1:3306/pos_inventory_demo"

    # Cegah dialog messagebox memblokir eksekusi otomatis
    mb.showinfo = lambda *a, **kw: None
    mb.showwarning = lambda *a, **kw: None
    mb.showerror = lambda *a, **kw: None
    mb.askyesno = lambda *a, **kw: True

    import desktop.main_window as mw_mod

    mw_mod.save_client_config = lambda *a, **kw: True
    mw_mod.messagebox = mb
    mw_mod.check_license_status = lambda: dict(demo_lic)

    # Pastikan _check_auth & check_pending_eod_notification tidak memunculkan popup login/EOD saat startup
    from desktop.main_window import MainWindow

    MainWindow._check_auth = lambda self: None
    MainWindow.check_pending_eod_notification = lambda self: None

    # Login langsung via API ke server demo terisolasi
    login_res = api_client.login("admin", "admin123")
    user = login_res["user"]

    win = MainWindow()
    win._on_login_success(user)
    win._update_license_badge(dict(demo_lic))
    win.update()
    return win


def build_chapters(win):
    """Definisikan skenario terurut untuk seluruh 10 kelompok Menu TOKOKU."""

    def ch_01_aplikasi(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.8)
        dash = win.views.get("dashboard")
        ctx.beat(
            "Antarmuka Utama & Bilah Menu",
            "Selamat datang di tutorial aplikasi TOKOKU POS. Di bagian atas tersedia sepuluh kelompok menu utama, identitas toko aktif, jam WIB real-time, serta status shift dan terminal kasir.",
            "Menu utama A sampai J, profil toko cabang, jam WIB, dan indikator status Shift serta Station POS.",
            target=win.header, zoom=1.18, settle=0.6,
        )
        ctx.beat(
            "Dashboard & Pintasan Cepat",
            "Halaman Dashboard merangkum omset hari ini, rincian metode pembayaran, grafik tren tujuh hari, dan delapan kartu pintasan cepat untuk akses harian tanpa membuka menu berulang kali.",
            "Ringkasan omset harian, grafik tren penjualan, serta 8 kartu pintasan cepat operasional.",
            target=dash, zoom=1.0, click=True, settle=0.5,
        )
        win.enter_standby_mode()
        ctx.pump(0.45)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Mode Siaga Terminal [Ctrl+L]",
            "Jika kasir meninggalkan meja sementara, tekan Ctrl L atau klik tombol Siaga untuk mengunci layar tanpa menutup transaksi maupun sesi shift.",
            "Kunci layar cepat [Ctrl+L]: mencegah akses tidak sah tanpa memutus sesi kasir aktif.",
            target=dlg, zoom=1.0, click=True, settle=0.4,
        )
        _close_extra_windows(win)
        win._open_activation_dialog(is_mandatory=False)
        ctx.pump(0.45)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Aktivasi Lisensi & Ganti Kasir",
            "Dari menu Aplikasi Anda juga dapat mengecek lisensi perangkat pada menu Aktivasi Aplikasi, mengganti sesi kasir melalui Logout, atau menutup aplikasi dengan aman.",
            "Aktivasi lisensi per perangkat, ganti sesi kasir (Logout), serta keluar aplikasi aman.",
            target=dlg, zoom=1.0, settle=0.4,
        )
        _close_extra_windows(win)

    def ch_02_penjualan(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("shift")
        ctx.pump(0.75)
        sh_v = win.views.get("shift")
        ctx.beat(
            "Manajemen Shift Kasir (X-Report)",
            "Pada menu Penjualan, kasir wajib membuka shift terlebih dahulu dengan mengisi modal kas awal laci. Layar ini menampilkan ringkasan penjualan per metode bayar dan riwayat shift secara langsung.",
            "Buka Shift dengan modal kas awal, pantau penjualan tunai/QRIS, dan cetak X-Report.",
            target=sh_v, zoom=1.0, settle=0.6,
        )
        win._open_cash_movement_modal()
        ctx.pump(0.5)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Kas Masuk & Kas Keluar Laci (BKM/BKK)",
            "Catat penambahan uang kembalian atau pengeluaran kas kecil non-penjualan seperti pembelian alat tulis melalui dialog Kas Masuk dan Kas Keluar agar saldo laci tetap akurat.",
            "Catat mutasi kas non-POS (Cash Drop / Paid Out) agar kas diharapkan selalu klop.",
            target=dlg, zoom=1.0, click=True, settle=0.4,
        )
        _close_extra_windows(win)

        win.switch_to_tab("pos")
        ctx.pump(1.1)
        pos_v = win.views.get("pos")
        # Simulasikan scan barcode produk ke keranjang POS agar daftar belanja & total tagihan tampil
        try:
            scan_ent = getattr(pos_v, "ent_scan", None)
            if scan_ent is not None and pos_v.products:
                for sm_bc in ("8998866200213", "8992745100010"):
                    scan_ent.delete(0, "end")
                    scan_ent.insert(0, sm_bc)
                    pos_v._on_enter_pressed()
                    ctx.pump(0.35)
        except Exception:
            pass
        ctx.beat(
            "Layar Transaksi Kasir POS [F1]",
            "Tekan F1 untuk membuka mode kasir layar penuh. Scan barcode barang ke kolom cari, tekan F4 untuk pembayaran tunai atau F8 untuk QRIS, lalu struk thermal tercetak otomatis.",
            "Mode kasir penuh [F1]: scan barcode [F2], bayar Tunai [F4] / QRIS [F8], cetak struk otomatis.",
            target=pos_v, zoom=1.0, settle=0.5,
        )
        win.close_pos_view()
        ctx.pump(0.45)

        win.switch_to_tab("sales_return")
        ctx.pump(0.7)
        ret_v = win.views.get("sales_return")
        ctx.beat(
            "Retur Penjualan Konsumen [F6]",
            "Untuk pengembalian barang pembeli, buka menu Retur Penjualan atau tekan F6. Cari nomor struk transaksi, tentukan jumlah retur, lalu stok dan kas refund otomatis tercatat.",
            "Cari nomor struk, pilih item retur, stok kembali ke rak dan pengembalian dana tercatat.",
            target=ret_v, zoom=1.0, settle=0.5,
        )
        _close_extra_windows(win)

    def ch_03_operasional(ctx):
        _close_extra_windows(win)
        for tab, title, narr, cap in [
            (
                "inventory",
                "Stock Opname Fisik (KKSO)",
                "Di menu Operasional, modul Inventori mengelola sesi Stock Opname fisik. Mulai sesi KKSO, input hitung fisik gudang maupun rak display, lalu finalisasi penyesuaian selisih.",
                "Stock Opname KKSO: hitung stok fisik gudang & display serta koreksi selisih teraudit.",
            ),
            (
                "pricetag",
                "Cetak Price Tag (Label Rak)",
                "Antrean Price Tag menampung perubahan harga dan promo aktif. Centang barang lalu cetak label harga rak secara massal maupun individual.",
                "Antrean cetak label rak otomatis dari update harga jual & promo toko aktif.",
            ),
            (
                "barcode_print",
                "Cetak Barcode Produk & Handbook Kasir",
                "Halaman Cetak Barcode digunakan untuk membuat stiker barcode produk eceran serta mencetak buku katalog barcode cepat untuk meja kasir.",
                "Cetak label stiker barcode produk (TSPL/A4) dan handbook barcode cepat kasir.",
            ),
            (
                "employee_schedule",
                "Jadwal Kerja Karyawan (Shift Roster)",
                "Kelola penugasan shift pagi, siang, malam, atau libur mingguan setiap karyawan melalui tabel roster, termasuk fitur salin jadwal antar minggu.",
                "Atur jadwal shift kerja karyawan per toko & salin pola jadwal antar minggu.",
            ),
            (
                "employee_leave",
                "Pengajuan Cuti, Izin, Sakit & Lembur",
                "Karyawan dapat mengajukan cuti tahunan, izin, sakit, maupun surat perintah lembur, lalu Supervisor menyetujui atau menolak sambil memantau kuota cuti.",
                "Pengajuan & persetujuan Cuti, Izin, Sakit, serta Lembur (SPKL) karyawan.",
            ),
            (
                "employee_id_card",
                "Cetak ID Card Karyawan (ISO/KTP + QR)",
                "Modul Cetak ID Card menampilkan pratinjau kartu ukuran standar ISO delapan koma lima kali lima koma empat sentimeter dengan foto enam kali delapan dan kode QR absensi.",
                "Cetak kartu identitas karyawan vertikal/horizontal ukuran ISO KTP + foto 6x8 + QR absensi.",
            ),
            (
                "attendance",
                "Absensi Karyawan Scan QR",
                "Karyawan cukup men-scan QR ID Card pada halaman Absensi untuk mencatat jam masuk dan pulang otomatis, atau Supervisor dapat melakukan koreksi kehadiran manual.",
                "Presensi masuk/pulang real-time dengan QR ID Card & monitoring keterlambatan.",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.7)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.5)

        win._run_inventory_recalculation()
        ctx.pump(0.45)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Rekalkulasi & Sinkronisasi Saldo Stok",
            "Gunakan utilitas Rekalkulasi Persediaan bila perlu menghitung ulang saldo stok real-time dari buku mutasi persediaan.",
            "Rekalkulasi ulang saldo stok aktual berdasarkan seluruh riwayat kartu stok.",
            target=dlg, zoom=1.0, settle=0.4,
        )
        _close_extra_windows(win)

    def ch_04_pembelian(ctx):
        _close_extra_windows(win)
        for tab, title, narr, cap in [
            (
                "procurement",
                "Siklus Pengadaan & Supply Chain Terpadu",
                "Menu Pembelian memandu pengadaan barang dari pemasok secara terurut, mulai dari permintaan pembelian PR, penerbitan PO resmi, penerimaan barang BPB, hingga retur pemasok.",
                "Pusat alur supply chain: pantau seluruh PR, PO, Penerimaan Barang, dan Retur Supplier.",
            ),
            (
                "procurement_pr",
                "Permintaan Pembelian (Purchase Request)",
                "Buat pengajuan kebutuhan barang berdasarkan stok minimum pada tab PR, lalu Supervisor atau Admin menyetujui item yang siap dipesan.",
                "Buat daftar rencana belanja barang (PR) dan lakukan persetujuan sebelum dibuat PO.",
            ),
            (
                "procurement_po",
                "Purchase Order (PO Supplier Resmi)",
                "Terbitkan dokumen Purchase Order resmi ke supplier lengkap dengan harga beli kesepakatan, estimasi tanggal kirim, dan termin pembayaran tunai atau tempo.",
                "Terbitkan PO resmi dari PR disetujui beserta syarat termin pembayaran tunai/tempo.",
            ),
            (
                "procurement_gr",
                "Penerimaan Barang Supplier (BPB / LPB)",
                "Saat barang tiba dari supplier, input jumlah terima, nomor batch, dan tanggal kedaluwarsa di BPB. Stok gudang, HPP rata-rata bergerak, dan utang supplier langsung terupdate.",
                "Input penerimaan fisik, batch & expired date; otomatis perbarui stok, HPP rata-rata, & Utang AP.",
            ),
            (
                "procurement_return",
                "Retur Pembelian ke Supplier",
                "Jika ditemukan barang rusak atau kedaluwarsa saat terima barang, catat retur pembelian agar stok berkurang dan nilai utang usaha ke supplier ikut terpotong.",
                "Catat pengembalian barang ke pemasok untuk memotong stok dan saldo utang supplier.",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.7)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.5)
        _close_extra_windows(win)

    def ch_05_master_data(ctx):
        _close_extra_windows(win)
        for tab, title, narr, cap in [
            (
                "master_products",
                "Master Data Produk & Harga Grosir",
                "Menu Master Data diawali dari Master Produk untuk mengelola kode SKU, barcode, kategori, harga modal, harga jual eceran, hingga tingkatan harga grosir.",
                "Kelola katalog SKU, barcode, HPP, harga eceran, stok minimum, serta harga bertingkat.",
            ),
            (
                "master_categories",
                "Master Kategori & Pengelompokan",
                "Kelompokkan produk berdasarkan kategori barang guna memudahkan filter pencarian barang dan analisis kontribusi penjualan per kategori.",
                "Atur kategori barang untuk pengelompokan katalog & laporan penjualan.",
            ),
            (
                "master_units",
                "Master Data Satuan Kemasan",
                "Kelola daftar satuan unit barang seperti Pcs, Bungkus, Botol, Pack, maupun Dus agar konsisten antara penerimaan gudang dan penjualan kasir.",
                "Standarisasi kode & nama satuan jual/beli produk (PCS, BKS, BTL, DUS).",
            ),
            (
                "master_racks",
                "Master Rak Display & Gudang",
                "Daftarkan kode rak area display toko maupun rak gudang belakang sehingga pergerakan stok antar rak dapat dilacak per lokasi.",
                "Atur rak display dan rak gudang serta penataan item planogram.",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.65)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.45)

        win.switch_to_tab("master_promos")
        ctx.pump(0.7)
        pv = win.views.get("master_promos")
        ctx.beat(
            "Master Data Promosi & Diskon",
            "Pada halaman Master Promosi, admin dapat memfilter dan memantau promosi aktif bertipe Potongan Langsung maupun Beli X Gratis Y secara seragam.",
            "Kelola promosi toko aktif dengan filter seragam: Potongan Langsung & Beli X Gratis Y.",
            target=pv, zoom=1.0, settle=0.5,
        )
        pv.open_add_promo_dialog()
        ctx.pump(0.55)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Form Promosi & Live Simulator Margin",
            "Pada dialog Tambah Promosi, pilih atau scan item target maupun item hadiah secara independen lalu lihat Live Simulator untuk memastikan promo tidak rugi di bawah HPP modal.",
            "Pilih/scan target & hadiah terpisah, cek proteksi margin real-time sebelum simpan promo.",
            target=dlg, zoom=1.0, click=True, settle=0.45,
        )
        _close_extra_windows(win)

        for tab, title, narr, cap in [
            (
                "master_customers",
                "Master Data Pelanggan & Poin Member",
                "Daftarkan pelanggan setia dalam tingkatan Regular, Silver, Gold, hingga Platinum beserta pencatatan poin belanja loyalitas mereka.",
                "Kelola database member pelanggan, tier keanggotaan, dan saldo poin loyalitas.",
            ),
            (
                "master_suppliers",
                "Master Data Supplier & Pemasok",
                "Simpan kontak, status PKP pajak, nomor rekening, dan jangka waktu jatuh tempo setiap pemasok untuk modul pembelian dan pelunasan utang.",
                "Kelola profil pemasok, NPWP/PKP, rekening bank, dan termin jatuh tempo (TOP).",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.65)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.45)
        _close_extra_windows(win)

    def ch_06_keuangan(ctx):
        _close_extra_windows(win)
        for tab, title, narr, cap in [
            (
                "accounting_ap",
                "Kelola Utang Usaha Supplier (AP)",
                "Di menu Keuangan, modul Utang Usaha memantau tagihan tempo penerimaan barang dari pemasok beserta pencatatan pembayaran atau cicilan utang hingga lunas.",
                "Pantau tagihan jatuh tempo supplier (AP), catat cicilan, dan potong retur pembelian.",
            ),
            (
                "accounting_ar",
                "Kelola Piutang Dagang Konsumen (AR)",
                "Modul Piutang Dagang mencatat tagihan penjualan kredit pelanggan beserta penerimaan angsuran piutang dan status keterlambatan.",
                "Kelola faktur piutang pelanggan kredit (AR) serta catat pelunasan bertahap.",
            ),
            (
                "report_tax_recap",
                "Rekapitulasi PPN & e-Faktur Pajak",
                "Lihat ringkasan PPN Keluaran dari penjualan kena pajak dibandingkan dengan PPN Masukan dari pembelian faktur pajak supplier.",
                "Rekapitulasi PPN Keluaran, PPN Masukan, dan DPP masa pajak siap pelaporan.",
            ),
            (
                "accounting_coa",
                "Bagan Akun (Chart of Accounts)",
                "Bagan Akun menyediakan daftar akun akuntansi standar ritel mulai dari Aset, Liabilitas, Ekuitas, Pendapatan, HPP, hingga Beban Operasional.",
                "Kelola struktur kode akun pembukuan (CoA) berpasangan untuk seluruh transaksi.",
            ),
            (
                "accounting_journal",
                "Buku Besar & Jurnal Umum (Double-Entry)",
                "Seluruh penjualan POS, BPB, pelunasan AP maupun AR, dan transaksi kas otomatis menghasilkan jurnal berpasangan seimbang di Buku Besar ini.",
                "Audit jurnal otomatis maupun jurnal manual dengan keseimbangan Debit & Kredit.",
            ),
            (
                "accounting_fixed_asset",
                "Daftar Aktiva Tetap & Penyusutan",
                "Catat aset toko seperti rak gondola atau perangkat komputer kasir, hitung nilai buku bersih, serta jalankan penyusutan bulanan otomatis.",
                "Inventaris aktiva tetap toko, nilai perolehan, buku bersih, & posting penyusutan.",
            ),
            (
                "accounting_opening_balance",
                "Saldo Awal & Modal Usaha",
                "Gunakan Saldo Awal untuk menginput posisi kas, saldo bank, persediaan, serta modal awal pemilik ketika pertama kali mulai memakai TOKOKU.",
                "Input saldo pembuka neraca (Kas, Bank, Utang/Piutang awal, dan Modal Pemilik).",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.7)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.45)
        _close_extra_windows(win)

    def ch_07_tutup_periode(ctx):
        _close_extra_windows(win)
        for tab, title, narr, cap in [
            (
                "eod",
                "Tutup Hari / End of Day (Z-Report)",
                "Di menu Tutup Periode, lakukan Tutup Harian di penghujung jam operasional toko untuk mengunci transaksi harian, merangkum Z-Report, dan memposting ringkasan jurnal harian.",
                "Rekonsiliasi harian toko: verifikasi semua shift tertutup lalu proses EOD & cetak Z-Report.",
            ),
            (
                "eom",
                "Tutup Bulan / Month End Closing (EOM)",
                "Pada akhir bulan, jalankan Tutup Bulan EOM untuk mengunci periode akuntansi bulanan, menjalankan penyusutan aset tetap, dan memastikan laporan keuangan konsisten.",
                "Kunci buku bulanan (EOM), amankan periode pembukuan, dan finalisasi laporan bulanan.",
            ),
            (
                "closing_archive",
                "Arsip Riwayat Penutupan Periode",
                "Semua dokumen hasil penutupan harian EOD maupun bulanan EOM tersimpan rapi di Arsip Periode untuk ditinjau ulang atau dicetak kembali kapan pun dibutuhkan.",
                "Riwayat arsip Z-Report harian dan closing bulanan siap tinjau & ekspor ulang.",
            ),
        ]:
            win.switch_to_tab(tab)
            ctx.pump(0.75)
            ctx.beat(title, narr, cap, target=win.views.get(tab), zoom=1.0, settle=0.5)
        _close_extra_windows(win)

    def ch_08_laporan(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.4)

        def _show_report(opener_fn, title, narr, cap, settle=0.8):
            _close_extra_windows(win)
            opener_fn()
            ctx.pump(settle)
            top = _find_first_toplevel(win)
            ctx.beat(title, narr, cap, target=top, zoom=1.0, settle=0.45)

        _show_report(
            win._open_report_sales_summary,
            "Laporan Penjualan (Nota, Detail & Item)",
            "Menu Laporan membuka jendela laporan layar penuh dengan filter tanggal serta ekspor Excel. Laporan Penjualan tersedia dalam mode ringkasan per nota, detail item, hingga rekap SKU.",
            "Laporan penjualan kasir: filter periode, lihat rincian nota, dan ekspor Excel/CSV.",
        )
        _show_report(
            win._open_report_sales_return,
            "Laporan Retur Penjualan Konsumen",
            "Pantau seluruh nota retur pelanggan beserta nilai pengembalian dana dan alasan retur pada Laporan Retur Penjualan.",
            "Audit seluruh transaksi pengembalian barang konsumen dan nilai refund.",
        )
        _show_report(
            win._open_report_purchase_bpb,
            "Laporan Pembelian & Penerimaan Barang (BPB)",
            "Tinjau rekap pembelian barang dari seluruh supplier lengkap dengan nilai DPP, PPN masukan, dan total faktur.",
            "Rekap histori penerimaan barang supplier (BPB/LPB) per periode & pemasok.",
        )
        _show_report(
            win._open_stock_overview_dialog,
            "Laporan Saldo, Kartu Stok & Mutasi LPPTK",
            "Laporan Persediaan menampilkan saldo stok terkini seluruh produk, Kartu Stok per barang, hingga rekapitulasi mutasi masuk dan keluar.",
            "Pantau saldo persediaan terkini, rincian Kartu Stok per SKU, dan rekap mutasi LPPTK.",
        )
        _show_report(
            win._open_report_financial,
            "Laporan Keuangan Backoffice (Neraca & Laba Rugi)",
            "Laporan Keuangan menyajikan Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, dan Catatan Atas Laporan Keuangan langsung dari Buku Besar.",
            "5 Laporan Keuangan lengkap (Neraca, Laba Rugi, Ekuitas, Arus Kas, CALK).",
        )
        _show_report(
            win._open_report_product_abc,
            "Analisis Pareto ABC & Barang Mati",
            "Gunakan Laporan Analisis Pareto ABC untuk menemukan produk penyumbang omset terbesar, serta laporan Barang Mati dan Audit Kasir untuk pengawasan toko.",
            "Identifikasi produk paling laris (Pareto ABC), stok lambat, dan anomali transaksi kasir.",
        )
        _show_report(
            win._open_report_attendance,
            "Laporan Rekapitulasi Absensi Karyawan",
            "Pantau tingkat kehadiran, keterlambatan, izin, sakit, cuti, dan jam kerja karyawan per periode dalam Laporan Absensi.",
            "Rekap kehadiran, keterlambatan, serta status cuti/izin karyawan terfilter tanggal.",
        )
        _close_extra_windows(win)

    def ch_09_pengaturan(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.45)

        def _show_setting_modal(opener_fn, title, narr, cap, settle=0.55):
            _close_extra_windows(win)
            opener_fn()
            ctx.pump(settle)
            dlg = _find_first_toplevel(win)
            ctx.beat(title, narr, cap, target=dlg, zoom=1.0, settle=0.4)

        _show_setting_modal(
            win._open_store_profile_dialog,
            "Profil Toko & Logo Cabang",
            "Di menu Pengaturan, atur identitas toko, alamat, nomor telepon, serta unggah logo usaha yang tampil pada aplikasi, struk kasir, dan ID Card karyawan.",
            "Ubah nama toko, alamat, telepon, dan logo cabang yang terhubung ke struk & ID Card.",
        )
        _show_setting_modal(
            win._open_receipt_template_dialog,
            "Pengaturan Tampilan Nota Struk",
            "Sesuaikan catatan kaki struk seperti ucapan terima kasih maupun informasi garansi retur untuk ukuran kertas thermal lima puluh delapan maupun delapan puluh milimeter.",
            "Konfigurasi header, footer pesan konsumen, & ukuran cetak nota struk thermal.",
        )
        _show_setting_modal(
            win._open_station_config_dialog,
            "Konfigurasi Station POS & Hardware",
            "Pilih identitas terminal kasir seperti POS-01, port printer thermal, serta sinkronisasi mode jaringan client maupun server.",
            "Pilih station register POS, pengaturan printer kasir, dan koneksi jaringan lokal.",
        )
        _show_setting_modal(
            win._open_rbac_dialog,
            "Hak Akses Pengguna (RBAC) & Foto Staf",
            "Kelola akun pengguna, role izin akses per modul, NIK, dan unggah foto karyawan enam kali delapan yang langsung tersinkron dengan modul cetak ID Card.",
            "Manajemen pengguna, role & permission granular, plus unggah foto profil karyawan 6x8.",
        )
        _show_setting_modal(
            win._open_telegram_config_dialog,
            "Konfigurasi Notifikasi Bot Telegram",
            "Hubungkan token Bot Telegram dan daftar ID penerima untuk mengirimkan laporan otomatis penjualan harian, peringatan stok kritis, maupun anomali kasir.",
            "Konfigurasi Bot Telegram untuk notifikasi EOD, stok minimum, & aktivitas penting toko.",
        )
        _show_setting_modal(
            win._open_database_config_dialog,
            "Koneksi Database MySQL & Backup / Restore",
            "Atur koneksi database pusat MySQL, jalankan sinkronisasi mirror SQLite offline, serta kelola pencadangan maupun pemulihan database secara terenkripsi.",
            "Pengaturan koneksi server MySQL, sinkronisasi offline, dan cadangan database.",
        )
        _close_extra_windows(win)

    def ch_10_about(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.45)

        win._show_about_dialog()
        ctx.pump(0.55)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Tentang TOKOKU POS",
            "Menu About menyediakan informasi versi resmi TOKOKU, profil station terminal, status lisensi perangkat, dan tombol pintas menuju alat diagnosa.",
            "Informasi versi aplikasi, status lisensi hardware, dan ringkasan arsitektur sistem.",
            target=dlg, zoom=1.0, settle=0.45,
        )
        _close_extra_windows(win)

        win._show_shortcuts_dialog()
        ctx.pump(0.55)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Daftar Tombol Pintas Keyboard Kasir",
            "Buka panduan Tombol Pintas untuk melihat seluruh shortcut keyboard kasir dan sistem seperti F1 ke POS, F2 fokus barcode, F4 bayar tunai, F8 QRIS, hingga F11 mode layar penuh.",
            "Referensi lengkap shortcut F1–F12, Ctrl+B Dashboard, Ctrl+L Siaga, & F5 Refresh.",
            target=dlg, zoom=1.0, settle=0.45,
        )
        _close_extra_windows(win)

        win._show_log_viewer_modal()
        ctx.pump(0.55)
        dlg = _find_first_toplevel(win)
        ctx.beat(
            "Pemantau Log Aktivitas & Folder Log",
            "Pemantau Log menampilkan catatan aktivitas aplikasi maupun galat teknis secara real-time, dan menu Folder Log membuka direktori file log untuk tim dukungan teknis.",
            "Tinjau catatan log operasional langsung di layar atau buka folder logs/ untuk troubleshooting.",
            target=dlg, zoom=1.0, settle=0.45,
        )
        _close_extra_windows(win)

    return [
        ("01_aplikasi", "1. Aplikasi", "Halaman Utama, Mode Siaga & Sesi Aplikasi",
         "Pengenalan antarmuka utama, Dashboard KPI & pintasan cepat, penguncian layar Ctrl+L, serta aktivasi dan manajemen sesi pengguna.",
         ch_01_aplikasi),
        ("02_penjualan", "2. Penjualan", "Transaksi Kasir POS, Shift & Retur Pembeli",
         "Alur lengkap harian kasir mulai buka shift, kas masuk/keluar laci, transaksi cepat POS [F1], hingga pengembalian barang [F6].",
         ch_02_penjualan),
        ("03_operasional", "3. Operasional", "Inventori KKSO, Price Tag, Barcode & Modul HRIS",
         "Operasional harian toko: Stock Opname (KKSO), cetak label harga & barcode, jadwal shift karyawan, cuti/izin/lembur, cetak ID Card 6x8 QR, dan absensi.",
         ch_03_operasional),
        ("04_pembelian", "4. Pembelian", "Siklus Pengadaan & Supply Chain (PR → PO → BPB → Retur)",
         "Proses pengadaan resmi dari permintaan stok PR, pemesanan PO ke pemasok, penerimaan barang & HPP di BPB, hingga retur supplier.",
         ch_04_pembelian),
        ("05_master_data", "5. Master Data", "Katalog Produk, Satuan, Rak, Promosi, Member & Supplier",
         "Pengelolaan data referensi utama ritel: produk & harga grosir, kategori, satuan, rak, promosi dengan live simulator, member, dan pemasok.",
         ch_05_master_data),
        ("06_keuangan", "6. Keuangan", "Utang/Piutang, Pajak PPN, CoA, Jurnal Umum & Aktiva Tetap",
         "Siklus akuntansi ritel terintegrasi: AP/AR, rekap PPN & e-Faktur, Bagan Akun, Jurnal Berpasangan, Aktiva Tetap, dan Saldo Awal.",
         ch_06_keuangan),
        ("07_tutup_periode", "7. Tutup Periode", "Tutup Hari (EOD Z-Report), Tutup Bulan (EOM) & Arsip",
         "Penutupan buku harian Z-Report, penutupan buku bulanan EOM beserta penguncian jurnal, serta peninjauan riwayat arsip.",
         ch_07_tutup_periode),
        ("08_laporan", "8. Laporan-laporan", "Laporan Penjualan, Pembelian, Stok, Keuangan & Audit",
         "Eksplorasi seluruh laporan analitik layar penuh: penjualan, retur, BPB, kartu stok & mutasi, 5 laporan keuangan, Pareto ABC, & absensi.",
         ch_08_laporan),
        ("09_pengaturan", "9. Pengaturan", "Profil Toko, Struk, Station POS, RBAC, Bot Telegram & DB",
         "Konfigurasi sistem toko: identitas cabang & logo, nota struk, terminal POS, hak akses RBAC + foto staf, Telegram, dan database MySQL.",
         ch_09_pengaturan),
        ("10_about", "10. About", "Informasi Aplikasi, Tombol Pintas & Pemantau Log",
         "Informasi versi dan lisensi TOKOKU, panduan shortcut keyboard kasir lengkap, serta pemantau log aktivitas sistem.",
         ch_10_about),
    ]


def main():
    parser = argparse.ArgumentParser(description="Rekam 10 Video Tutorial Lengkap TOKOKU POS")
    parser.add_argument("--only", help="Slug menu dipisah koma, misal: 01_aplikasi,02_penjualan", default=None)
    parser.add_argument("--skip-seed", action="store_true", help="Pakai DB tutorial yang sudah ada")
    parser.add_argument("--out", help="Direktori output", default=str(PROJECT_ROOT / "demo-out"))
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    db_path = out_dir / "_work" / "tutorial.db"
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["ALLOW_SQLITE_FALLBACK"] = "true"

    # 1. Pastikan DB demo terisolasi sudah disiapkan SEBELUM app/desktop diimpor
    from tools.tutorial_seed import seed_tutorial_database

    if not args.skip_seed or not db_path.exists():
        seed_tutorial_database(str(db_path))

    # 2. Jalankan FastAPI di thread lokal pada port privat bebas
    port, _server = _start_isolated_server(str(db_path))
    print(f"[Tutorial Server] Aktif pada http://127.0.0.1:{port} (DB: {db_path.name})")

    # 3. Luncurkan MainWindow & mulai perekaman tutorial
    from tools.tutorial_studio import TutorialDirector

    win = _launch_main_window(port)
    director = TutorialDirector(win, out_dir)
    chapters = build_chapters(win)

    if args.only:
        tokens = [t.strip() for t in args.only.split(",") if t.strip()]
        selected = [c for c in chapters if any(t == c[0] or t in c[0] for t in tokens)]
    else:
        selected = chapters
    if not selected:
        raise SystemExit(f"Chapter '{args.only}' tidak ditemukan. Pilihan: {[c[0] for c in chapters]}")

    try:
        for slug, label, title, summary, fn in selected:
            director.record_chapter(slug, label, title, summary, fn)
        director.write_guides()
    finally:
        _close_extra_windows(win)
        try:
            win.destroy()
        except Exception:
            pass

    print(f"\nSelesai! {len(director.chapters)} video tutorial tersimpan di: {director.videos_dir}")
    print(f"Panduan Markdown: {out_dir / 'PANDUAN_LENGKAP_TOKOKU.md'}")
    print(f"Portal Pemutar  : {out_dir / 'index.html'}")


if __name__ == "__main__":
    main()
