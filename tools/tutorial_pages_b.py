"""
Skenario Video Tutorial Per Halaman — Bagian B (Menu 6 s/d Menu 10: 32 Halaman).
"""

from __future__ import annotations

from typing import Callable, List, Tuple


def build_pages_b(win, h: dict) -> List[Tuple[str, str, str, str, Callable]]:
    import tkinter as tk
    from tkinter import ttk

    close_extra = h["close_extra_windows"]
    find_top = h["find_first_toplevel"]
    find_view = h["find_view_in_top"]
    find_text = h["find_widget_by_text"]
    pump_until = h["pump_until"]
    select_row = h["select_row"]
    walk = h["walk_widgets"]

    # =========================================================================
    # 6. MENU KEUANGAN (7 HALAMAN)
    # =========================================================================
    def pg_06_01_utang_usaha_ap(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_ap")
        ap_v = win.views.get("accounting_ap")
        pump_until(ctx, lambda: bool(ap_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Kelola Utang Usaha AP (Overview)",
            "Halaman Utang Usaha mencatat seluruh kewajiban faktur pembelian tempo kepada pemasok beserta histori cicilan pelunasannya.",
            "Halaman Utang Usaha (AP): pantau faktur tempo supplier & jadwal jatuh tempo.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(ap_v.tree, 0)
        ctx.beat(
            "Tabel Faktur Utang & Tombol Bayar Cicilan",
            "Pilih tagihan utang pemasok pada tabel lalu klik Bayar Cicilan atau Pelunasan untuk mencatat pembayaran tanpa membuat jurnal manual.",
            "Zoom tabel tagihan Utang Supplier (AP) dan tombol aksi bayar cicilan.",
            target=[ap_v.tree, getattr(ap_v, "btn_pay", ap_v.tree)], zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(ap_v, "_open_selected_pay_modal") and ap_v.tree.get_children():
            ap_v._open_selected_pay_modal()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            ap_dlg = find_top(win)
            if ap_dlg is not None:
                if hasattr(ap_dlg, "_set_full_amount"):
                    try:
                        ap_dlg._set_full_amount()
                        ctx.pump(0.25)
                    except Exception:
                        pass
                ctx.beat(
                    "Simulasi Input Pembayaran / Cicilan Utang AP",
                    "Isi nominal pembayaran penuh atau cicilan sebagian, pilih akun kas atau bank transfer, lengkapi nomor referensi bukti transfer, lalu simpan untuk menjurnal pelunasan otomatis.",
                    "Zoom form bayar utang AP: isi nominal, akun bank/kas, & referensi transfer.",
                    target=getattr(ap_dlg, "card_container", ap_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Utang Usaha Selesai",
            "Sisa utang supplier langsung berkurang seketika dan jurnal pembayaran kas otomatis terbentuk seimbang.",
            "Zoom out penutup: pengelolaan utang usaha terintegrasi dengan Buku Besar.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_02_piutang_dagang_ar(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_ar")
        ar_v = win.views.get("accounting_ar")
        pump_until(ctx, lambda: bool(ar_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Kelola Piutang Dagang AR (Overview)",
            "Halaman Piutang Dagang AR mengelola seluruh tagihan penjualan kredit pelanggan member lengkap dengan tanggal jatuh tempo dan riwayat cicilan masuk.",
            "Halaman Piutang Dagang (AR): pantau piutang member & terima pembayaran angsuran.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(ar_v.tree, 0)
        ctx.beat(
            "Daftar Piutang Member & Sisa Tagihan",
            "Pilih baris piutang pelanggan untuk melihat nilai pokok piutang, jumlah yang sudah diangsur, serta sisa tagihan yang belum lunas.",
            "Zoom daftar Piutang Dagang (AR): kode piutang, nama pelanggan, jatuh tempo, & sisa.",
            target=ar_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(ar_v, "_open_selected_pay_modal") and ar_v.tree.get_children():
            ar_v._open_selected_pay_modal()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            ar_dlg = find_top(win)
            if ar_dlg is not None:
                try:
                    entries_ar = [w for w in walk(ar_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if entries_ar:
                        entries_ar[0].delete(0, "end")
                        entries_ar[0].insert(0, "150000")
                        ctx.pump(0.25)
                except Exception:
                    pass
                ctx.beat(
                    "Simulasi Terima Angsuran / Pelunasan Piutang AR",
                    "Masukkan nominal angsuran diterima seperti contoh seratus lima puluh ribu rupiah, pilih metode kas atau transfer, lalu simpan agar saldo piutang berkurang dan kas bertambah.",
                    "Zoom form angsuran AR: ketik nominal bayar Rp 150.000 & pilih metode bayar.",
                    target=getattr(ar_dlg, "card_container", ar_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Piutang Dagang Selesai",
            "Setiap pembayaran angsuran member tercetak kuitansinya dan langsung masuk ke jurnal penerimaan kas.",
            "Zoom out penutup: pencatatan piutang dagang member aman & terstruktur.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_03_rekap_ppn_efaktur(ctx):
        close_extra(win)
        win.switch_to_tab("report_tax_recap")
        tax_v = win.views.get("report_tax_recap")
        pump_until(ctx, lambda: getattr(tax_v, "tax_summary", None) is not None, 4.0)
        ctx.beat(
            "Halaman Rekapitulasi PPN & e-Faktur (Overview)",
            "Halaman Rekap PPN merangkum total Pajak Pertambahan Nilai Keluaran dari penjualan kasir, PPN Masukan dari faktur pembelian BPB, serta nilai kurang bayar masa pajak.",
            "Halaman PPN & e-Faktur: ringkasan PPN Keluaran, Masukan, & ekspor CSV SPT Masa.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        ctx.beat(
            "Banner PPN Keluaran, PPN Masukan & Kurang/Lebih Bayar",
            "Perhatikan panel ringkasan pajak di atas: sistem otomatis menyelisihkan PPN Keluaran terhadap PPN Masukan beserta penyesuaian nota retur pada bulan pajak terpilih.",
            "Zoom banner KPI PPN: DPP, PPN Keluaran, PPN Masukan, Retur, & net kurang bayar.",
            target=getattr(tax_v, "kpi_banner", tax_v), zoom=1.48, highlight=True, settle=0.45,
        )
        if hasattr(tax_v, "notebook") and getattr(tax_v, "tab_keluaran", None) is not None:
            tax_v.notebook.select(tax_v.tab_keluaran)
            ctx.pump(0.45)
            ctx.beat(
                "Audit Tab Transaksi PPN & Ekspor CSV e-Faktur",
                "Berpindah ke tab Pajak Keluaran atau Pajak Masukan untuk memeriksa angka DPP dan PPN per nomor nota serta mengekspor CSV e-Faktur dan Excel laporan pajak.",
                "Zoom tabel transaksi PPN Keluaran siap audit DPP/PPN & ekspor CSV e-Faktur.",
                target=getattr(tax_v, "tree_keluaran", tax_v), zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        ctx.beat(
            "Halaman Rekapitulasi PPN Selesai",
            "Data perpajakan toko selalu sinkron langsung dari transaksi kasir dan faktur pembelian.",
            "Zoom out penutup: rekap PPN dan CSV e-Faktur siap digunakan untuk pelaporan pajak.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_04_bagan_akun_coa(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_coa")
        coa_v = win.views.get("accounting_coa")
        pump_until(ctx, lambda: bool(coa_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Bagan Akun Chart of Accounts (Overview)",
            "Bagan Akun atau Chart of Accounts menyediakan kode akun akuntansi standar ritel untuk kelompok Aset, Liabilitas, Ekuitas, Pendapatan, HPP, dan Beban Usaha.",
            "Halaman Bagan Akun (CoA): daftar lengkap kode akun neraca & laba rugi toko.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(coa_v.tree, 0)
        ctx.beat(
            "Struktur Kode Akun & Kelompok Saldo Normal",
            "Pilih baris akun untuk memeriksa kode, nama akun, tipe klasifikasi, saldo normal debit atau kredit, serta saldo berjalan akun.",
            "Zoom struktur Bagan Akun standar untuk seluruh pencatatan buku besar.",
            target=coa_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        add_btn = find_text(coa_v, "Tambah")
        if add_btn is not None:
            try:
                add_btn.invoke()
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                c_dlg = find_top(win)
                if c_dlg is not None:
                    entries_coa = [w for w in walk(c_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if len(entries_coa) >= 2:
                        entries_coa[0].delete(0, "end")
                        entries_coa[0].insert(0, "6199")
                        entries_coa[1].delete(0, "end")
                        entries_coa[1].insert(0, "Beban Kemasan Tambahan (Demo)")
                        ctx.pump(0.25)
                    ctx.beat(
                        "Simulasi Tambah Akun Baru di CoA",
                        "Apabila toko membutuhkan akun beban atau kas baru, klik Tambah Akun lalu ketik kode akun dan nama akun seperti contoh dummy ini.",
                        "Zoom form Tambah Akun CoA: isi kode akun 6199, nama akun, & tipe kelompok.",
                        target=getattr(c_dlg, "card_container", c_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                    )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Bagan Akun Selesai",
            "Struktur CoA yang konsisten menjaga seluruh penjurnalan otomatis dan laporan keuangan akurat.",
            "Zoom out penutup: Bagan Akun CoA siap menopang seluruh jurnal toko.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_05_jurnal_umum_gl(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_journal")
        jrn_v = win.views.get("accounting_journal")
        pump_until(ctx, lambda: bool(jrn_v.tree_master.get_children()), 4.0)
        ctx.beat(
            "Halaman Buku Besar & Jurnal Umum (Overview)",
            "Buku Besar menampung seluruh catatan jurnal berpasangan Double-Entry hasil transaksi penjualan, retur, penerimaan barang, maupun penyesuaian manual.",
            "Halaman Buku Besar (GL): audit master jurnal di atas & pasangan Debit/Kredit di bawah.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(jrn_v.tree_master, 0)
        if hasattr(jrn_v, "_on_master_selected"):
            try:
                jrn_v._on_master_selected()
                ctx.pump(0.45)
            except Exception:
                pass
        ctx.beat(
            "Audit Detail Pasangan Debit & Kredit Jurnal",
            "Klik salah satu nomor jurnal pada tabel atas untuk melihat rincian baris Debit dan Kredit yang selalu seimbang di tabel bagian bawah.",
            "Zoom detail baris Debit & Kredit berpasangan sesuai standar akuntansi.",
            target=getattr(jrn_v, "tree_detail", jrn_v.tree_master), zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(jrn_v, "_on_add_manual"):
            jrn_v._on_add_manual()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            j_dlg = find_top(win)
            if j_dlg is not None:
                try:
                    entries_j = [w for w in walk(j_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if entries_j:
                        entries_j[0].delete(0, "end")
                        entries_j[0].insert(0, "Biaya Listrik & Internet Toko (Demo)")
                        ctx.pump(0.25)
                except Exception:
                    pass
                ctx.beat(
                    "Simulasi Input Jurnal Penyesuaian Manual",
                    "Untuk beban operasional non-POS seperti bayar listrik atau sewa, buka Tambah Jurnal Manual lalu masukkan baris Debit dan Kredit sampai indikator seimbang.",
                    "Zoom form Jurnal Manual dengan pengecek keseimbangan otomatis Debit = Kredit.",
                    target=getattr(j_dlg, "card_container", j_dlg), zoom=1.36, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Jurnal Umum Selesai",
            "Jurnal yang terkunci setelah Tutup Bulan menjaga integritas catatan keuangan dari perubahan mundur.",
            "Zoom out penutup: seluruh transaksi dan penyesuaian tercatat di Buku Besar.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_06_aktiva_tetap(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_fixed_asset")
        fa_v = win.views.get("accounting_fixed_asset")
        pump_until(ctx, lambda: bool(fa_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Daftar Aktiva Tetap (Overview)",
            "Modul Aktiva Tetap mencatat seluruh inventaris bernilai seperti Rak Gondola, Etalase, hingga PC Kasir beserta harga perolehan, umur ekonomis, dan nilai bukunya.",
            "Halaman Aktiva Tetap: kelola aset inventaris toko, cetak stiker, & hitung penyusutan.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(fa_v.tree, 0)
        ctx.beat(
            "Daftar Inventaris Aset, Akumulasi & Nilai Buku",
            "Pilih aset seperti Rak Gondola atau PC Kasir untuk memeriksa akumulasi penyusutan bulanan, nilai buku bersih, serta mencetak stiker label kode aset.",
            "Zoom daftar Aktiva Tetap: kode aset, lokasi, umur ekonomis, & nilai buku bersih.",
            target=fa_v.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(fa_v, "_on_open_depreciation_modal"):
            fa_v._on_open_depreciation_modal()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            dep_dlg = find_top(win)
            if dep_dlg is not None:
                ctx.beat(
                    "Dialog Posting Penyusutan Aktiva Tetap Bulanan",
                    "Setiap akhir bulan, klik Posting Penyusutan Bulanan lalu pilih bulan dan tahun agar beban penyusutan seluruh aset aktif dijurnal otomatis ke Buku Besar.",
                    "Zoom dialog Posting Penyusutan otomatis ke beban penyusutan & akumulasi GL.",
                    target=getattr(dep_dlg, "card_container", dep_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Aktiva Tetap Selesai",
            "Perhitungan penyusutan konsisten menjaga nilai aset di Neraca dan beban di Laba Rugi tetap akurat.",
            "Zoom out penutup: pengelolaan aset inventaris toko dan penyusutan selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_06_07_saldo_awal(ctx):
        close_extra(win)
        win.switch_to_tab("accounting_opening_balance")
        ob_v = find_top(win) or win.views.get("accounting_opening_balance")
        ctx.pump(0.6)
        ctx.beat(
            "Halaman Saldo Awal Neraca & Modal (Overview)",
            "Halaman Saldo Awal dipakai saat migrasi atau awal pembukaan toko untuk menginput saldo Kas Laci, Saldo Bank, Nilai Persediaan awal, hingga Modal Pemilik.",
            "Halaman Saldo Awal: masukkan posisi saldo pembuka akun sebelum operasional dimulai.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        ob_summary = getattr(ob_v, "summary_box", None) or getattr(ob_v, "card_container", ob_v)
        ctx.beat(
            "Indikator Keseimbangan Saldo Awal Debit = Kredit",
            "Isi nominal saldo masing-masing akun pada kolom yang tersedia dan pastikan indikator total Debit dan Kredit di bagian ringkasan menunjukkan status seimbang sebelum disimpan.",
            "Zoom panel Saldo Awal: pastikan total aset Debit seimbang dengan Liabilitas + Ekuitas.",
            target=ob_summary, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Halaman Saldo Awal Selesai",
            "Saldo awal yang tersimpan langsung membentuk posisi awal Neraca dan Buku Besar perusahaan.",
            "Zoom out penutup: saldo pembuka akun siap menunjang laporan keuangan.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 7. MENU TUTUP PERIODE (3 HALAMAN)
    # =========================================================================
    def pg_07_01_tutup_hari_eod(ctx):
        close_extra(win)
        win.switch_to_tab("eod")
        eod_v = win.views.get("eod")
        ctx.pump(0.65)
        ctx.beat(
            "Halaman Tutup Hari End of Day EOD (Overview)",
            "Di penghujung operasional harian toko, jalankan End of Day EOD untuk merangkum seluruh shift ke dokumen Z-Report, mengunci transaksi tanggal tersebut, dan memposting jurnal harian.",
            "Halaman Tutup Hari (EOD): cek tanggal pending closing & eksekusi Z-Report resmi.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        eod_target = [getattr(eod_v, "tree_pending", eod_v), getattr(eod_v, "btn_eod_exec", eod_v)]
        ctx.beat(
            "Periksa Pending Shift & Tombol Eksekusi EOD",
            "Tabel atas menampilkan daftar tanggal operasional yang belum closing beserta jumlah shift masih terbuka. Pastikan seluruh shift kasir ditutup sebelum menekan Tutup Hari EOD.",
            "Zoom daftar tanggal belum closing & tombol Tutup Hari (Z-Report).",
            target=eod_target, zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        if hasattr(eod_v, "_switch_tab"):
            eod_v._switch_tab("hist")
            ctx.pump(0.55)
            if eod_v.tree.get_children():
                select_row(eod_v.tree, 0)
                if hasattr(eod_v, "_view_selected_z_report"):
                    eod_v._view_selected_z_report()
                    pump_until(ctx, lambda: find_top(win) is not None, 3.5)
                    z_dlg = find_top(win)
                    if z_dlg is not None:
                        ctx.beat(
                            "Pratinjau Dokumen Z-Report Penutupan Harian",
                            "Riwayat Z-Report menampilkan omset keseluruhan hari per metode pembayaran, total HPP, laba kotor, serta mutasi kas yang siap dicetak pada printer struk.",
                            "Zoom pratinjau Z-Report harian resmi untuk audit pemilik toko.",
                            target=z_dlg, zoom=1.34, highlight=True, settle=0.45,
                        )
        close_extra(win)
        ctx.beat(
            "Halaman Tutup Hari EOD Selesai",
            "Rutinitas EOD setiap tutup toko menjaga kas harian dan jurnal akuntansi selalu terkunci tertib.",
            "Zoom out penutup: proses End of Day & Z-Report selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_07_02_tutup_bulan_eom(ctx):
        close_extra(win)
        win.switch_to_tab("eom")
        eom_v = win.views.get("eom")
        ctx.pump(0.6)
        ctx.beat(
            "Halaman Tutup Bulan Month End EOM (Overview)",
            "Pada akhir bulan berjalan, buka Tutup Bulan EOM untuk melakukan verifikasi saldo bulanan serta mengunci seluruh jurnal akuntansi bulan tersebut agar aman dari perubahan mundur.",
            "Halaman Tutup Bulan (EOM): pratinjau konsistensi saldo & penguncian buku bulanan.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        eom_ctrl = [getattr(eom_v, "ent_eom_month", eom_v), getattr(eom_v, "btn_eom_preview", eom_v), getattr(eom_v, "btn_eom_exec", eom_v)]
        ctx.beat(
            "Pilih Bulan Tahun, Pratinjau & Jalankan EOM",
            "Tentukan bulan dan tahun yang akan ditutup, klik Pratinjau untuk memastikan tidak ada EOD tertunda, lalu jalankan Tutup Bulan untuk memfinalisasi periode akuntansi.",
            "Zoom kontrol periode EOM: pilih bulan/tahun, pratinjau saldo, & eksekusi tutup bulan.",
            target=eom_ctrl, zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Tutup Bulan EOM Selesai",
            "Laporan bulanan setelah EOM terkunci rapi di Arsip Periode dan Buku Besar.",
            "Zoom out penutup: penutupan buku bulanan EOM selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_07_03_arsip_periode(ctx):
        close_extra(win)
        win.switch_to_tab("closing_archive")
        arch_v = win.views.get("closing_archive")
        pump_until(ctx, lambda: bool(arch_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Arsip Riwayat Penutupan Periode (Overview)",
            "Seluruh dokumen hasil penutupan shift X-Report, penutupan harian EOD Z-Report, hingga penutupan bulanan EOM tersimpan terpusat di Arsip Riwayat Penutupan.",
            "Halaman Arsip Closing: telusuri riwayat dokumen shift, harian EOD, & bulanan EOM.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(arch_v.tree, 0)
        ctx.beat(
            "Daftar Dokumen Closing & Tinjau Ulang Laporan",
            "Saring jenis penutupan yang dicari lalu klik dua kali atau tekan tombol Buka Laporan untuk meninjau ulang atau mencetak ulang arsip resmi.",
            "Zoom tabel arsip closing: nomor dokumen, tanggal periode, total omset, & status.",
            target=arch_v.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Arsip Periode Selesai",
            "Dokumen audit historis toko mudah ditemukan kapan saja saat pemeriksaan keuangan.",
            "Zoom out penutup: seluruh arsip penutupan periode terjaga aman.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 8. MENU LAPORAN-LAPORAN (11 HALAMAN)
    # =========================================================================
    def pg_08_01_laporan_penjualan(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_report_sales_summary()
        pump_until(ctx, lambda: find_top(win) is not None, 3.5)
        tp = find_top(win)
        sv = find_view(tp, "report_mode")
        pump_until(ctx, lambda: bool(getattr(getattr(sv, "tree", None), "get_children", lambda: [])()), 4.0)
        ctx.beat(
            "Laporan Penjualan Kasir (Overview)",
            "Laporan Penjualan menampilkan seluruh transaksi kasir lengkap dengan filter rentang tanggal, pencarian nota, tiga mode tampilan, dan ekspor ke Excel maupun CSV.",
            "Laporan Penjualan: ringkasan omset kasir, laba kotor, pajak PPN, & ekspor Excel.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        if hasattr(sv, "kpi_frame"):
            ctx.beat(
                "Kartu KPI Omset, Laba Margin & Pajak PPN",
                "Panel KPI di atas merangkum otomatis total penjualan kotor, nilai laba margin, jumlah struk transaksi, serta nilai PPN periode berjalan.",
                "Zoom panel KPI Penjualan: omset kotor, laba margin, jumlah transaksi, & pajak.",
                target=sv.kpi_frame, zoom=1.48, highlight=True, settle=0.45,
            )
        if hasattr(sv, "set_report_mode"):
            sv.set_report_mode("items")
            pump_until(ctx, lambda: bool(sv.tree.get_children()), 4.0)
            ctx.beat(
                "Simulasi Ganti Mode Rekap Per Barang (SKU Terlaris)",
                "Beralih ke mode Per Item Produk untuk melihat rincian kuantitas terjual, omset, HPP, serta margin laba masing-masing SKU barang.",
                "Zoom tabel Mode Per Item SKU: analisis produk penyumbang omset & margin tertinggi.",
                target=sv.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        close_extra(win)
        ctx.beat(
            "Laporan Penjualan Selesai",
            "Laporan dapat dicetak langsung maupun diekspor ke file spreadsheet untuk analisis lanjutan.",
            "Zoom out penutup: seluruh rincian penjualan nota hingga per item tersedia instan.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def _simple_report_page(opener_fn, overview_t, overview_n, overview_c, zoom_t, zoom_n, zoom_c, end_t, end_n):
        def _fn(ctx):
            close_extra(win)
            win.switch_to_tab("dashboard")
            ctx.pump(0.3)
            opener_fn()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            tp = find_top(win)
            vw = find_view(tp, "tree")
            ctx.pump(0.75)
            ctx.beat(overview_t, overview_n, overview_c, target=None, zoom=1.0, highlight=False, settle=0.45)
            tree_w = getattr(vw, "tree", None)
            if tree_w is not None and tree_w.get_children():
                select_row(tree_w, 0)
            ctx.beat(zoom_t, zoom_n, zoom_c, target=tree_w or tp, zoom=1.40, click=True, highlight=True, settle=0.45)
            close_extra(win)
            ctx.beat(end_t, end_n, "Zoom out penutup: laporan siap filter periode & ekspor Excel/CSV.", target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5)
        return _fn

    pg_08_01b_laporan_penjualan_detail = _simple_report_page(
        win._open_report_sales_detail,
        "Laporan Penjualan — Detail per Nota (Overview)",
        "Laporan Penjualan Detail per Nota menampilkan rincian setiap struk belanja beserta item barang, diskon, pajak PPN, dan metode pembayaran per nota.",
        "Laporan Penjualan Detail: periksa rincian item dan pembayaran di tiap nota kasir.",
        "Zoom Tabel Detail Nota Penjualan",
        "Pilih baris nota untuk memeriksa isi belanjaan, potongan diskon promo maupun member, serta nilai bersih transaksi pada setiap nomor struk.",
        "Zoom rincian baris nota penjualan lengkap per nomor transaksi & metode bayar.",
        "Laporan Penjualan Detail Selesai",
        "Seluruh detail nota penjualan siap diaudit dan diekspor ke Excel kapan saja.",
    )
    pg_08_01c_laporan_penjualan_item = _simple_report_page(
        win._open_report_sales_items,
        "Laporan Penjualan per Items / Produk (Overview)",
        "Laporan Penjualan per Items merangkum total kuantitas terjual, omset kotor, HPP modal, serta margin laba untuk setiap SKU produk pada periode pilihan.",
        "Laporan Penjualan per Item: pantau produk terlaris, omset, HPP, & margin per SKU.",
        "Zoom Tabel Rekap Penjualan per Produk",
        "Gunakan filter tanggal dan pencarian barang untuk mengetahui SKU paling laris serta kontribusi keuntungan masing-masing produk.",
        "Zoom rekap penjualan per produk lengkap dengan qty terjual, omset, & margin.",
        "Laporan Penjualan per Items Selesai",
        "Data performa produk per item memudahkan keputusan restok dan penentuan promosi berikutnya.",
    )
    pg_08_02_laporan_retur_penjualan = _simple_report_page(
        win._open_report_sales_return,
        "Laporan Retur Penjualan Konsumen (Overview)",
        "Laporan Retur Penjualan merangkum seluruh pengembalian barang konsumen lengkap dengan nomor nota asal, alasan retur, cara refund, dan nominal pengembalian.",
        "Laporan Retur Penjualan: audit histori barang kembali dari konsumen.",
        "Zoom Daftar Retur Penjualan & Total Nilai Refund",
        "Periksa rincian barang diretur, alasan kerusakan, metode pengembalian kas atau non-tunai, serta total nilai refund dalam periode terpilih.",
        "Zoom tabel histori Retur Penjualan lengkap per nomor retur & nota asal.",
        "Laporan Retur Penjualan Selesai",
        "Audit rutin laporan retur membantu mendeteksi kualitas kemasan produk maupun kedisiplinan prosedur pengembalian.",
    )
    pg_08_02b_laporan_penggunaan_promosi = _simple_report_page(
        win._open_report_promo_usage,
        "Laporan Penggunaan Promosi (Overview)",
        "Laporan Penggunaan Promosi menyajikan riwayat pemakaian seluruh jenis promo selama periode terpilih lengkap dengan frekuensi pakai dan nilai potongan diskon.",
        "Laporan Penggunaan Promosi: filter jenis promo & rentang tanggal pemakaian.",
        "Zoom Rekap Pemakaian Promo & Nilai Diskon",
        "Saring berdasarkan jenis promosi dan rentang tanggal untuk mengevaluasi efektivitas program promo terhadap penjualan toko.",
        "Zoom rincian penggunaan promosi lengkap dengan omset & total nilai diskon.",
        "Laporan Penggunaan Promosi Selesai",
        "Evaluasi rutin penggunaan promosi membantu menjaga efektivitas biaya diskon dan margin toko.",
    )
    pg_08_03_laporan_pembelian_bpb = _simple_report_page(
        win._open_report_purchase_bpb,
        "Laporan Pembelian & Penerimaan BPB (Overview)",
        "Laporan Pembelian BPB menyajikan seluruh riwayat penerimaan barang dari berbagai pemasok lengkap dengan nomor Surat Jalan, DPP, PPN masukan, dan nilai tagihan.",
        "Laporan Pembelian BPB: rekap faktur barang masuk & pajak masukan supplier.",
        "Zoom Tabel Rekapitulasi BPB, DPP & PPN Masukan",
        "Saring berdasarkan tanggal atau nama pemasok untuk mencocokkan total tagihan faktur pembelian sebelum melakukan pelunasan ke supplier.",
        "Zoom daftar BPB per pemasok lengkap dengan nilai DPP, PPN masukan, & total tagihan.",
        "Laporan Pembelian BPB Selesai",
        "Seluruh riwayat belanja pengadaan barang terdokumentasi rapi dan siap diekspor ke Excel.",
    )
    pg_08_04_laporan_retur_pembelian = _simple_report_page(
        win._open_report_purchase_return,
        "Laporan Retur Pembelian ke Supplier (Overview)",
        "Laporan Retur Pembelian merekam semua pengembalian barang rusak atau kedaluwarsa kepada pemasok beserta nilai pengurang utangnya.",
        "Laporan Retur Pembelian: pantau barang kembali ke supplier & potongan tagihan.",
        "Zoom Tabel Histori Retur Supplier & Nilai Potongan",
        "Lihat referensi BPB asal, kuantitas barang dikembalikan, alasan pengembalian, serta nilai potongan saldo utang usaha ke pemasok.",
        "Zoom rincian nota retur pembelian ke supplier terfilter periode.",
        "Laporan Retur Pembelian Selesai",
        "Pastikan setiap potongan tagihan retur telah dikurangkan saat melunasi faktur pemasok.",
    )

    pg_08_04b_laporan_utang_ap = _simple_report_page(
        win._open_report_accounting_ap,
        "Laporan Utang Usaha ke Supplier / AP (Overview)",
        "Laporan Utang Usaha AP menampilkan seluruh saldo faktur pembelian tempo kepada pemasok, pembayaran cicilan, dan tanggal jatuh tempo.",
        "Laporan Utang AP: pantau sisa kewajiban ke supplier & tanggal jatuh tempo faktur.",
        "Zoom Daftar Saldo Utang Supplier & Jatuh Tempo",
        "Gunakan laporan ini untuk merencanakan jadwal pembayaran utang dagang kepada pemasok agar tidak melewati batas tempo.",
        "Zoom tabel utang usaha AP per faktur pembelian dan pemasok.",
        "Laporan Utang Usaha AP Selesai",
        "Arus kas pembayaran supplier tetap terkendali dan siap diekspor ke Excel.",
    )
    pg_08_04c_laporan_piutang_ar = _simple_report_page(
        win._open_report_accounting_ar,
        "Laporan Piutang Dagang Konsumen / AR (Overview)",
        "Laporan Piutang Dagang AR merangkum saldo tagihan penjualan kredit pelanggan member, histori cicilan, dan jatuh tempo pelunasan.",
        "Laporan Piutang AR: pantau sisa tagihan pelanggan kredit & jadwal penagihan.",
        "Zoom Daftar Saldo Piutang Pelanggan & Status Lunas",
        "Periksa daftar pelanggan yang masih memiliki saldo piutang berjalan beserta total nilai angsuran yang telah dibayarkan.",
        "Zoom tabel piutang dagang AR lengkap per nomor nota dan pelanggan.",
        "Laporan Piutang Dagang AR Selesai",
        "Penagihan piutang pelanggan menjadi lebih tertib dan terpantau rapi.",
    )
    pg_08_04d_laporan_rekap_ppn = _simple_report_page(
        win._open_report_tax_recap,
        "Laporan Rekapitulasi PPN & e-Faktur Pajak (Overview)",
        "Laporan Rekapitulasi PPN merangkum PPN Keluaran penjualan, PPN Masukan pembelian, dan selisih kurang atau lebih bayar masa pajak berjalan.",
        "Laporan Rekap PPN: ringkasan PPN Keluaran, Masukan, & ekspor e-Faktur.",
        "Zoom Rincian Rekap PPN & Ekspor e-Faktur",
        "Saring masa pajak sesuai kebutuhan untuk memeriksa dasar pengenaan pajak, nilai PPN, serta kesiapan berkas e-Faktur.",
        "Zoom rincian PPN Keluaran dan Masukan terfilter periode pajak.",
        "Laporan Rekapitulasi PPN Selesai",
        "Pelaporan pajak bulanan lebih cepat dan akurat berkat rekapitulasi otomatis.",
    )
    def pg_08_05_laporan_saldo_stok(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_stock_overview_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.5)
        tp = find_top(win)
        sv = find_view(tp, "notebook")
        pump_until(ctx, lambda: bool(getattr(getattr(sv, "tree", None), "get_children", lambda: [])()), 4.0)
        ctx.beat(
            "Laporan Saldo Stok, Kartu Stok & Mutasi LPPTK (Overview)",
            "Laporan Persediaan menyatukan tiga laporan penting: Posisi Saldo dan Nilai Aset Stok, Kartu Stok historis per barang, dan Rekapitulasi Mutasi Stok LPPTK.",
            "Laporan Persediaan: posisi saldo stok terkini, kartu stok SKU, & rekap mutasi LPPTK.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Tab 1 — Posisi Saldo & Nilai Aset Persediaan",
            "Tab pertama menampilkan stok gudang, stok rak display, modal HPP rata-rata, nilai aset tertanam, dan penanda status stok aman atau menipis.",
            "Zoom tabel Saldo Stok: stok gudang, display, & total nilai modal barang.",
            target=getattr(sv, "tree", tp), zoom=1.42, highlight=True, settle=0.45,
        )
        if hasattr(sv, "switch_to_stock_card"):
            sv.switch_to_stock_card()
            ctx.pump(0.6)
            ctx.beat(
                "Tab 2 — Audit Kartu Stok Historis per SKU",
                "Berpindah ke tab Kartu Stok untuk melacak pergerakan masuk dan keluar secara kronologis tiap nomor transaksi hingga saldo akhir.",
                "Zoom tab Kartu Stok: audit kronologis setiap perubahan stok suatu produk.",
                target=getattr(sv, "tab_card", tp), zoom=1.35, click=True, highlight=True, settle=0.45,
            )
        if hasattr(sv, "switch_to_movement_summary"):
            sv.switch_to_movement_summary()
            ctx.pump(0.6)
            ctx.beat(
                "Tab 3 — Rekapitulasi Mutasi Stok LPPTK",
                "Tab ketiga menyajikan ringkasan saldo awal, total masuk, total keluar, serta saldo akhir seluruh barang dalam satuan kuantitas dan rupiah.",
                "Zoom tab LPPTK: rekapitulasi mutasi masuk-keluar seluruh katalog barang.",
                target=getattr(sv, "tab_movement", tp), zoom=1.35, click=True, highlight=True, settle=0.45,
            )
        close_extra(win)
        ctx.beat(
            "Laporan Persediaan & Mutasi Stok Selesai",
            "Tiga sudut pandang stok tersebut memastikan pengawasan gudang dan rak selalu akurat tanpa selisih tersembunyi.",
            "Zoom out penutup: Saldo Stok, Kartu Stok, dan LPPTK siap audit kapan saja.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    pg_08_06_laporan_hasil_kkso = _simple_report_page(
        win._open_kkso_report_dialog,
        "Laporan Hasil Stock Opname KKSO (Overview)",
        "Laporan Hasil KKSO merangkum histori seluruh sesi Stock Opname baik yang masih aktif, telah difinalisasi, maupun dibatalkan beserta nilai varian selisihnya.",
        "Laporan Hasil KKSO: arsip berita acara opname, varian selisih, & log revisi.",
        "Zoom Riwayat Sesi KKSO & Akses Berita Acara / Revisi",
        "Pilih satu sesi KKSO pada tabel untuk mencetak ulang Berita Acara Stock Opname atau memeriksa catatan audit revisi hitung ulangnya.",
        "Zoom tabel histori sesi KKSO lengkap dengan cakupan opname & nilai selisih.",
        "Laporan Hasil Stock Opname Selesai",
        "Seluruh dokumentasi hasil audit fisik stok tersimpan rapi untuk evaluasi susut barang toko.",
    )

    def pg_08_07_laporan_keuangan(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_report_financial()
        pump_until(ctx, lambda: find_top(win) is not None, 3.5)
        tp = find_top(win)
        fv = find_view(tp, "notebook")
        pump_until(ctx, lambda: bool(getattr(fv, "report_data", None)), 4.5)
        ctx.beat(
            "Laporan Keuangan Backoffice 5 Standar (Overview)",
            "Laporan Keuangan menyusun otomatis lima laporan akuntansi resmi langsung dari Buku Besar: Neraca, Laba Rugi, Perubahan Ekuitas, Arus Kas, dan Catatan Atas Laporan Keuangan.",
            "Laporan Keuangan Backoffice: Neraca, Laba Rugi, Ekuitas, Arus Kas, & CALK.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        if hasattr(fv, "notebook") and getattr(fv, "tab_bs", None) is not None:
            fv.notebook.select(fv.tab_bs)
            ctx.pump(0.35)
            ctx.beat(
                "Tab 1 — Neraca Keuangan (Balance Sheet)",
                "Tab Neraca memperlihatkan posisi Aset Lancar, Kas, Persediaan, Aktiva Tetap, Liabilitas Utang, serta Modal Pemilik dalam keseimbangan sempurna.",
                "Zoom tab Neraca: pantau posisi aset, kewajiban utang, & ekuitas modal toko.",
                target=getattr(fv, "tab_bs", tp), zoom=1.34, click=True, highlight=True, settle=0.45,
            )
        if hasattr(fv, "notebook") and getattr(fv, "tab_is", None) is not None:
            fv.notebook.select(fv.tab_is)
            ctx.pump(0.35)
            ctx.beat(
                "Tab 2 — Laporan Laba Rugi (Income Statement)",
                "Berpindah ke tab Laba Rugi untuk melihat pendapatan penjualan bersih dikurangi HPP rata-rata bergerak serta beban operasional hingga memperoleh laba bersih.",
                "Zoom tab Laba Rugi: pendapatan bersih, HPP, laba kotor, biaya, & laba bersih.",
                target=getattr(fv, "tab_is", tp), zoom=1.34, click=True, highlight=True, settle=0.45,
            )
        close_extra(win)
        ctx.beat(
            "Laporan Keuangan Backoffice Selesai",
            "Seluruh lima laporan keuangan tersedia lengkap dan dapat diekspor ke Excel kapan pun dibutuhkan.",
            "Zoom out penutup: laporan keuangan standar akuntansi siap diaudit dan diekspor.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    pg_08_08_laporan_pareto_abc = _simple_report_page(
        win._open_report_product_abc,
        "Laporan Analisis Pareto ABC (Overview)",
        "Analisis Pareto ABC mengelompokkan seluruh produk menjadi Kelas A penyumbang delapan puluh persen omset, Kelas B lima belas persen, dan Kelas C sisanya.",
        "Analisis Pareto ABC: identifikasi barang penggerak omset & margin terbesar.",
        "Zoom Peringkat Kelas A, B, C & Kontribusi Margin Produk",
        "Gunakan peringkat ini untuk memprioritaskan stok barang Kelas A jangan sampai kosong sekaligus mengevaluasi margin keuntungan per barang.",
        "Zoom tabel peringkat Pareto ABC lengkap dengan persentase kontribusi kumulatif.",
        "Laporan Analisis Pareto ABC Selesai",
        "Strategi pembelian stok menjadi lebih tajam berdasarkan data kontribusi omset nyata.",
    )
    pg_08_09_laporan_barang_mati = _simple_report_page(
        win._open_report_dead_stock,
        "Laporan Barang Mati & Slow-Moving (Overview)",
        "Laporan Barang Mati mendeteksi produk yang menumpuk tanpa transaksi dalam kurun waktu tertentu agar modal kerja tidak tertahan lama di rak.",
        "Laporan Dead Stock: deteksi barang lambat laku & nilai modal tertahan di rak.",
        "Zoom Daftar Barang Lambat Laku & Nilai Modal Tertahan",
        "Perhatikan nilai rupiah modal tertahan dan jumlah hari sejak penjualan terakhir untuk menentukan strategi diskon obral atau pengurangan order ulang.",
        "Zoom tabel barang slow-moving lengkap dengan stok gudang/display & nilai modalnya.",
        "Laporan Barang Mati Selesai",
        "Pantau laporan ini secara berkala untuk menjaga perputaran uang tunai toko tetap sehat.",
    )
    pg_08_10_laporan_audit_kasir = _simple_report_page(
        win._open_report_cashier_audit,
        "Laporan Audit Kinerja & Anomali Kasir (Overview)",
        "Laporan Audit Kasir mengawasi performa keamanan operasional masing-masing kasir meliputi jumlah transaksi, selisih kas laci, serta frekuensi void atau retur.",
        "Audit Kasir: evaluasi ketelitian kas laci & pengawasan anomali pembatalan nota.",
        "Zoom Indikator Selisih Laci & Skor Anomali Kasir",
        "Pemilik toko dapat segera melihat kasir mana yang sering mengalami selisih uang laci kurang lebih ataupun frekuensi retur tinggi.",
        "Zoom rincian kinerja transaksi, selisih shift, & catatan retur per akun kasir.",
        "Laporan Audit Kasir Selesai",
        "Pengawasan objektif menjaga kedisiplinan kerja tim kasir dan mencegah kebocoran.",
    )
    pg_08_10b_laporan_pembatalan_pos = _simple_report_page(
        win._open_report_cart_void,
        "Laporan Pembatalan Item & Keranjang POS (Overview)",
        "Laporan Pembatalan Item dan Keranjang POS mencatat setiap aksi hapus item atau batal keranjang beserta alasan, nama kasir, dan pengawas yang memberi otorisasi.",
        "Laporan Pembatalan POS: audit void item/keranjang berdasarkan alasan, tanggal, & kasir.",
        "Zoom Log Otorisasi Pembatalan Item Kasir",
        "Saring berdasarkan alasan, rentang tanggal, atau nama kasir untuk memantau anomali pembatalan transaksi dan mencegah kecurangan di meja kasir.",
        "Zoom riwayat pembatalan item keranjang lengkap dengan otorisasi supervisor.",
        "Laporan Pembatalan POS Selesai",
        "Jejak audit pembatalan keranjang menjaga keamanan dan kejujuran transaksi harian toko.",
    )
    pg_08_11_laporan_absensi = _simple_report_page(
        win._open_report_attendance,
        "Laporan Rekapitulasi Absensi Karyawan (Overview)",
        "Laporan Absensi merangkum rekap kehadiran seluruh staf meliputi jumlah hari hadir, keterlambatan, izin, sakit, cuti, hingga akumulasi jam lembur.",
        "Laporan Absensi: rekapitulasi hadir, telat, izin, cuti, & lembur siap penggajian.",
        "Zoom Tabel Rekap Kehadiran & Ekspor Data Penggajian",
        "Saring rentang tanggal gajian atau nama cabang lalu ekspor hasilnya langsung ke Excel sebagai bahan perhitungan payroll.",
        "Zoom tabel rekap absensi per karyawan siap ekspor Excel & CSV.",
        "Laporan Rekap Absensi Selesai",
        "Integrasi jadwal shift, QR absensi, dan laporan kehadiran menghemat waktu administrasi HR toko.",
    )

    pg_08_12_pusat_keputusan_owner = _simple_report_page(
        win._open_report_owner_insights,
        "Pusat Keputusan Owner (Overview)",
        "Pusat Keputusan Owner menyatukan analisis target penjualan, efektivitas promo, efisiensi jadwal staf, serta penghematan biaya operasional toko dalam satu layar.",
        "Pusat Keputusan Owner: ringkasan target, promo, jadwal staf, & efisiensi biaya.",
        "Zoom Ringkasan Insight & Rekomendasi Keputusan Toko",
        "Tinjau indikator kinerja utama dan saran prioritas tindakan untuk membantu pemilik toko mengambil keputusan bisnis berbasis data aktual.",
        "Zoom panel analisis strategis & rekomendasi efisiensi operasional toko.",
        "Pusat Keputusan Owner Selesai",
        "Gunakan layar ini secara rutin untuk memantau pertumbuhan dan efisiensi bisnis toko.",
    )
    # =========================================================================
    # 9. MENU PENGATURAN (8 HALAMAN)
    # =========================================================================
    def pg_09_01_profil_toko(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_store_profile_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Pengaturan Profil Toko (Overview)",
            "Pada Profil Toko, admin mengatur nama usaha, alamat cabang, nomor telepon, serta logo toko yang otomatis tampil di header aplikasi, struk kasir, dan ID Card karyawan.",
            "Dialog Profil Toko: atur identitas cabang & logo resmi usaha.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Detail Identitas Cabang & Unggah Logo Toko",
            "Perbarui kolom nama toko atau alamat sesuai cabang aktif, klik Pilih Logo untuk memuat gambar perusahaan, lalu simpan agar seluruh cetakan diperbarui seketika.",
            "Zoom form Profil Toko: identitas usaha, telepon, NPWP, & pratinjau logo.",
            target=getattr(dlg, "card_container", dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Pengaturan Profil Toko Selesai",
            "Identitas toko pada struk belanja maupun dokumen laporan langsung mengikuti pengaturan ini.",
            "Zoom out penutup: pengaturan profil & logo cabang selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_02_tampilan_nota_struk(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_receipt_template_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Pengaturan Tampilan Nota Struk (Overview)",
            "Pengaturan Tampilan Struk mengatur format lebar kertas printer thermal lima puluh delapan atau delapan puluh milimeter, tampilan barcode nota, serta catatan kaki struk.",
            "Dialog Template Nota Struk: sesuaikan lebar kertas & pesan footer struk belanja.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        prev = getattr(dlg, "txt_preview", None) or getattr(dlg, "card_container", dlg)
        ctx.beat(
            "Kotak Pratinjau Langsung Struk Thermal",
            "Setiap perubahan centang opsi cetak atau teks ucapan terima kasih di kiri langsung terlihat hasilnya secara nyata pada kotak pratinjau struk di kanan.",
            "Zoom pratinjau langsung struk thermal sesuai pengaturan ukuran kertas & opsi cetak.",
            target=prev, zoom=1.48, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Pengaturan Nota Struk Selesai",
            "Kasir dapat mencetak struk belanja yang rapi, informatif, dan sesuai ukuran kertas toko.",
            "Zoom out penutup: template tampilan nota struk siap digunakan.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_03_konfigurasi_station(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_station_config_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Konfigurasi Station POS (Overview)",
            "Pengaturan Station POS menghubungkan komputer kasir dengan kode terminal seperti POS-01, printer struk thermal lokal, laci uang kasir, serta mode jaringan LAN lokal.",
            "Dialog Station POS: daftarkan nomor register kasir & deteksi printer/IP lokal.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Deteksi Hardware, IP LAN Lokal & Terminal Terdaftar",
            "Aplikasi mendeteksi otomatis alamat IP jaringan lokal komputer, hostname, serta printer terpasang agar beberapa komputer kasir dapat terhubung bersamaan ke satu server.",
            "Zoom konfigurasi station: IP LAN komputer lokal, pilihan printer, & daftar terminal.",
            target=getattr(dlg, "card_container", dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Konfigurasi Station POS Selesai",
            "Setiap shift kasir kini tercatat jelas berasal dari komputer terminal mana.",
            "Zoom out penutup: pengaturan perangkat keras station POS selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_04_hak_akses_rbac(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_rbac_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 5.0)
        rb_dlg = find_top(win)
        pump_until(ctx, lambda: bool(getattr(getattr(rb_dlg, "tree_users", None), "get_children", lambda: [])()), 10.0)
        ctx.beat(
            "Halaman Hak Akses & Pengguna RBAC (Overview)",
            "Manajemen Pengguna dan Hak Akses mengatur seluruh akun karyawan di toko beserta pembagian izin menu granular berdasarkan jabatan atau perannya.",
            "Dialog RBAC: kelola daftar akun pengguna & matriks izin akses per role staf.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        if hasattr(rb_dlg, "tree_users"):
            select_row(rb_dlg.tree_users, 1 if len(rb_dlg.tree_users.get_children()) > 1 else 0)
            ctx.beat(
                "Tab 1 — Daftar Akun Karyawan & Role",
                "Pilih salah satu staf pada daftar akun lalu klik Edit Pengguna untuk mengatur NIK, cabang penugasan, kata sandi, maupun foto profil enam kali delapan.",
                "Zoom daftar pengguna sistem: pilih akun untuk menyunting role, NIK, & foto profil.",
                target=rb_dlg.tree_users, zoom=1.40, click=True, highlight=True, settle=0.45,
            )
            if hasattr(rb_dlg, "_open_edit_user_dialog"):
                rb_dlg._open_edit_user_dialog()
                pump_until(ctx, lambda: (find_top(win) is not None and find_top(win) is not rb_dlg), 3.0)
                u_dlg = find_top(win)
                if u_dlg is not None and u_dlg is not rb_dlg:
                    p_widgets = [getattr(u_dlg, "lbl_photo_preview", None), getattr(u_dlg, "btn_choose_photo", None), getattr(u_dlg, "btn_remove_photo", None)]
                    p_target = p_widgets if all(p_widgets) else getattr(u_dlg, "card_container", u_dlg)
                    ctx.beat(
                        "Unggah Foto Karyawan 6x8 di Form Pengguna",
                        "Foto yang diunggah di form pengguna otomatis dipakai pada desain Cetak ID Card karyawan dan kartu verifikasi scan absensi harian.",
                        "Zoom area Foto Profil 6x8: unggah/hapus foto staf tersinkron otomatis ke ID Card.",
                        target=p_target, zoom=1.70, click=True, highlight=True, settle=0.45,
                    )
                    try:
                        u_dlg.destroy()
                    except Exception:
                        pass
                    ctx.pump(0.3)
        if hasattr(rb_dlg, "notebook"):
            try:
                rb_dlg.notebook.select(1)
                ctx.pump(0.4)
                ctx.beat(
                    "Tab 2 — Matriks 52 Izin Akses Granular per Role",
                    "Pada tab Daftar Role, admin dapat mencentang secara rinci hak akses tiap role seperti izin buka POS, void nota, approve PR, hingga tutup buku.",
                    "Zoom tab Daftar Role: atur checklist hak akses granular untuk Admin, SPV, & Kasir.",
                    target=getattr(rb_dlg, "tree_roles", rb_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Hak Akses RBAC Selesai",
            "Pembagian wewenang yang ketat menjaga keamanan kasir, persetujuan pengadaan, dan data keuangan toko.",
            "Zoom out penutup: pengaturan pengguna & hak akses RBAC selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_05_bot_telegram(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_telegram_config_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Konfigurasi Bot Telegram (Overview)",
            "Integrasi Bot Telegram mengirimkan laporan otomatis langsung ke ponsel pemilik atau kepala toko saat tutup shift, retur kasir, stok menipis, hingga backup harian.",
            "Dialog Bot Telegram: atur penerima notifikasi & jenis event peringatan otomatis.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Checklist Event Peringatan & Daftar Penerima",
            "Masukkan token bot serta Chat ID penerima, centang peristiwa operasional yang ingin dipantau secara langsung, dan gunakan tombol Uji Kirim untuk mengetes koneksi.",
            "Zoom pengaturan Bot Telegram: token, daftar Chat ID penerima, & pemicu laporan.",
            target=getattr(dlg, "card_container", dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Pengaturan Bot Telegram Selesai",
            "Pemilik tetap memperoleh ringkasan toko secara instan meski sedang berada di luar lokasi.",
            "Zoom out penutup: notifikasi real-time Telegram siap memantau operasional toko.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_06_koneksi_database(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_database_config_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Pengaturan Koneksi Database MySQL (Overview)",
            "Dialog Koneksi Database mengatur hubungan aplikasi ke server database MySQL utama maupun cadangan cermin SQLite lokal saat koneksi jaringan terputus.",
            "Dialog Koneksi Database: atur host server MySQL, port, user, & nama database.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Konfigurasi Server Database & Tombol Tes Koneksi",
            "Isi alamat IP server MySQL di jaringan LAN atau localhost, nomor port, serta kredensial database lalu klik Uji Koneksi sebelum menyimpan pengaturan.",
            "Zoom form parameter koneksi MySQL serta tombol Tes Koneksi Server.",
            target=getattr(dlg, "card_container", dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Pengaturan Koneksi Database Selesai",
            "Dual-engine MySQL dan cermin lokal SQLite menjaga kasir tetap berjalan tangguh dalam kondisi online maupun offline.",
            "Zoom out penutup: pengaturan konektivitas database selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_07_backup_restore(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_backup_restore_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Backup & Restore Database (Overview)",
            "Modul Backup dan Restore melindungi aset data toko lewat pencadangan file SQL maupun SQLite disertai checksum verifikasi SHA-256, jaring pengaman sebelum restore, dan jadwal otomatis harian.",
            "Dialog Backup & Restore: cadangkan database manual, verifikasi SHA-256, & jadwalkan harian.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Panel Backup Manual, Restore Terverifikasi & Penjadwalan",
            "Anda dapat melakukan Backup Manual seketika, memilih arsip cadangan untuk Restore dengan validasi checksum otomatis, maupun mengaktifkan Task Scheduler cadangan harian Windows.",
            "Zoom kontrol Backup Manual, daftar arsip Restore aman, & jadwal otomatis Windows.",
            target=getattr(dlg, "card_container", dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Halaman Backup & Restore Selesai",
            "Pencadangan terjadwal plus pemeriksaan integritas otomatis menjaga data transaksi toko aman dari kerusakan perangkat.",
            "Zoom out penutup: ketahanan & pemulihan data database terjaga optimal.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_09_08_reset_database(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._open_database_reset_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Reset Database Toko Baru Khusus Admin (Overview)",
            "Fitur Reset Database disediakan khusus Administrator ketika ingin mengosongkan data uji coba menjadi toko bersih baru maupun mengulang dari master awal.",
            "Dialog Reset Database: fasilitas khusus Admin untuk membersihkan transaksi uji coba.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Lapisan Proteksi Password Admin & Konfirmasi Ketat",
            "Karena bersifat sensitif, sistem mewajibkan pilihan cakupan reset, verifikasi ulang sandi Admin aktif, dan ketikan kata konfirmasi sebelum proses reset dapat dijalankan.",
            "Zoom proteksi berlapis: verifikasi sandi Admin & konfirmasi kata kunci wajib.",
            target=getattr(dlg, "card_container", dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Halaman Reset Database Selesai",
            "Pastikan selalu membuat cadangan Backup terlebih dahulu sebelum menjalankan reset di lingkungan produksi.",
            "Zoom out penutup: pengamanan berlapis mencegah penghapusan data tak disengaja.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 10. MENU ABOUT (3 HALAMAN)
    # =========================================================================
    def pg_10_01_tentang_tokoku(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._show_about_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Tentang Aplikasi TOKOKU POS (Overview)",
            "Jendela Tentang TOKOKU POS memuat informasi versi perangkat lunak terkini, arsitektur aplikasi desktop, identitas stasiun terminal aktif, serta status lisensi.",
            "Dialog Tentang TOKOKU: informasi versi rilis, arsitektur sistem, & status lisensi.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Detail Informasi Versi & Status Perangkat",
            "Periksa nomor versi rilis serta informasi teknis aplikasi kapan saja saat melakukan pembaruan atau konsultasi teknis.",
            "Zoom panel informasi versi TOKOKU POS dan status stasiun terminal aktif.",
            target=getattr(dlg, "card_container", dlg), zoom=1.42, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Halaman Tentang Aplikasi Selesai",
            "Gunakan menu About untuk mengecek kelengkapan informasi sistem sebelum menghubungi tim dukungan.",
            "Zoom out penutup: informasi versi & identitas stasiun mudah dilihat.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_10_02_tombol_pintas(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._show_shortcuts_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        dlg = find_top(win)
        ctx.beat(
            "Halaman Panduan Tombol Pintas Keyboard (Overview)",
            "Jendela Tombol Pintas menyajikan daftar lengkap shortcut keyboard agar kasir bekerja cepat tanpa harus sering memindahkan tangan ke mouse.",
            "Dialog Tombol Pintas Keyboard: panduan cepat F1–F12 & kombinasi tombol navigasi.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Daftar Shortcut Kasir F1–F12 & Navigasi Cepat",
            "Hafalkan pintasan populer seperti F1 ke layar POS, F2 fokus kolom barcode, F4 pembayaran Tunai, F8 QRIS, F12 Bayar Struk, Ctrl B ke Dashboard, serta Ctrl L kunci Mode Siaga.",
            "Zoom tabel pintasan keyboard lengkap: operasi kasir cepat & bebas mouse.",
            target=getattr(dlg, "card_container", dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Halaman Tombol Pintas Selesai",
            "Dengan menguasai tombol pintas ini, antrean pelanggan di meja kasir dapat dilayani jauh lebih singkat.",
            "Zoom out penutup: panduan shortcut kasir siap dipraktikkan setiap hari.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_10_03_pemantau_log(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.3)
        win._show_log_viewer_modal()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        lg_dlg = find_top(win)
        ctx.beat(
            "Halaman Pemantau Log Aktivitas Sistem (Overview)",
            "Pemantau Log menampilkan catatan aktivitas server maupun desktop secara langsung untuk membantu menelusuri pesan sistem atau galat koneksi bila terjadi kendala.",
            "Dialog Pemantau Log: baca riwayat catatan sistem & cari kata kunci langsung di layar.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        if lg_dlg is not None and hasattr(lg_dlg, "ent_search"):
            try:
                lg_dlg.ent_search.delete(0, "end")
                lg_dlg.ent_search.insert(0, "POS")
                if hasattr(lg_dlg, "_search_text"):
                    lg_dlg._search_text()
                    ctx.pump(0.3)
            except Exception:
                pass
        ctx.beat(
            "Simulasi Pencarian Kata Kunci pada Log Program",
            "Ketik kata kunci pencarian seperti kata POS di kotak cari untuk langsung menyorot baris aktivitas terkait, atau gunakan Buka Folder Log jika ingin mengirim file catatan.",
            "Zoom kolom cari log dummy 'POS' & baris catatan sistem real-time.",
            target=getattr(lg_dlg, "card_container", lg_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Seluruh Panduan Video Per Halaman Selesai",
            "Terima kasih telah mengikuti panduan aplikasi desktop TOKOKU POS. Gunakan portal video per halaman ini kapan saja sesuai modul yang sedang dibuka.",
            "Zoom out penutup: Pemantau Log & seluruh video panduan per halaman selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.55,
        )

    return [
        # 6. Keuangan (7)
        ("06_01_utang_usaha_ap", "6. Keuangan", "Kelola Utang Usaha (AP & Cicilan)",
         "Memantau daftar faktur pembelian tempo kepada pemasok beserta simulasi pembayaran cicilan dan pelunasan otomatis ke jurnal.", pg_06_01_utang_usaha_ap),
        ("06_02_piutang_dagang_ar", "6. Keuangan", "Kelola Piutang Dagang (AR & Cicilan)",
         "Mengelola buku tagihan penjualan kredit pelanggan member serta menerima angsuran pembayaran piutang.", pg_06_02_piutang_dagang_ar),
        ("06_03_rekap_ppn_efaktur", "6. Keuangan", "Kelola Rekap PPN & e-Faktur Pajak",
         "Menghitung PPN Keluaran vs PPN Masukan masa pajak berjalan beserta audit transaksi dan ekspor CSV e-Faktur.", pg_06_03_rekap_ppn_efaktur),
        ("06_04_bagan_akun_coa", "6. Keuangan", "Bagan Akun (Chart of Accounts)",
         "Menjelajahi struktur kode akun akuntansi ritel Aset hingga Beban serta simulasi penambahan akun baru CoA.", pg_06_04_bagan_akun_coa),
        ("06_05_jurnal_umum_gl", "6. Keuangan", "Buku Besar & Jurnal Umum (General Ledger)",
         "Mengaudit jurnal Double-Entry otomatis per transaksi dan simulasi pengisian Jurnal Penyesuaian Manual seimbang.", pg_06_05_jurnal_umum_gl),
        ("06_06_aktiva_tetap", "6. Keuangan", "Aktiva Tetap (Asset Register)",
         "Mengelola daftar inventaris aset toko, nilai buku bersih, serta dialog posting penyusutan bulanan otomatis ke GL.", pg_06_06_aktiva_tetap),
        ("06_07_saldo_awal", "6. Keuangan", "Saldo Awal & Modal Usaha",
         "Menginput saldo pembuka kas, bank, persediaan, dan modal awal dengan pengecekan keseimbangan Debit = Kredit.", pg_06_07_saldo_awal),
        # 7. Tutup Periode (3)
        ("07_01_tutup_hari_eod", "7. Tutup Periode", "Tutup Hari / End of Day (Z-Report)",
         "Memeriksa tanggal yang belum tutup hari, memastikan semua shift telah tertutup, & meninjau pratinjau Z-Report.", pg_07_01_tutup_hari_eod),
        ("07_02_tutup_bulan_eom", "7. Tutup Periode", "Tutup Bulan / Month End (EOM Report)",
         "Memilih periode bulan/tahun penutupan buku bulanan, pratinjau konsistensi saldo, & penguncian jurnal.", pg_07_02_tutup_bulan_eom),
        ("07_03_arsip_periode", "7. Tutup Periode", "Arsip Riwayat Penutupan Periode",
         "Menelusuri riwayat seluruh arsip dokumen closing shift, harian EOD Z-Report, dan bulanan EOM.", pg_07_03_arsip_periode),
        # 8. Laporan-laporan (11)
        ("08_01_laporan_penjualan", "8. Laporan-laporan", "Laporan Penjualan (Ringkasan per Nota)",
         "Memfilter laporan omset penjualan kasir, kartu KPI margin & pajak, serta ringkasan per nota siap ekspor Excel.", pg_08_01_laporan_penjualan),
        ("08_01b_laporan_penjualan_detail", "8. Laporan-laporan", "Laporan Penjualan (Detail per Nota)",
         "Menampilkan rincian setiap struk belanja lengkap dengan item barang, diskon, PPN, dan metode pembayaran per nota.", pg_08_01b_laporan_penjualan_detail),
        ("08_01c_laporan_penjualan_item", "8. Laporan-laporan", "Laporan Penjualan per Items / Produk",
         "Merangkum kuantitas terjual, omset kotor, HPP modal, dan margin keuntungan per SKU produk.", pg_08_01c_laporan_penjualan_item),
        ("08_02_laporan_retur_penjualan", "8. Laporan-laporan", "Laporan Retur Penjualan Konsumen",
         "Menganalisis riwayat retur pembeli beserta nota asal, alasan pengembalian, dan total nilai refund.", pg_08_02_laporan_retur_penjualan),
        ("08_02b_laporan_penggunaan_promosi", "8. Laporan-laporan", "Laporan Penggunaan Promosi (Penjualan Promosi)",
         "Mengevaluasi pemakaian jenis promosi berdasarkan rentang tanggal lengkap dengan nilai diskon dan ekspor Excel.", pg_08_02b_laporan_penggunaan_promosi),
        ("08_03_laporan_pembelian_bpb", "8. Laporan-laporan", "Laporan Pembelian & Penerimaan Barang (BPB / LPB)",
         "Rekapitulasi faktur BPB dari supplier lengkap dengan rincian Surat Jalan, DPP, PPN masukan, & nilai tagihan.", pg_08_03_laporan_pembelian_bpb),
        ("08_04_laporan_retur_pembelian", "8. Laporan-laporan", "Laporan Retur Pembelian ke Supplier",
         "Meninjau daftar retur pembelian barang rusak/kadaluarsa ke pemasok dan nilai pengurang tagihan utang.", pg_08_04_laporan_retur_pembelian),
        ("08_04b_laporan_utang_ap", "8. Laporan-laporan", "Laporan Utang Usaha ke Supplier (AP)",
         "Memantau saldo faktur pembelian tempo kepada pemasok, pembayaran cicilan, dan tanggal jatuh tempo.", pg_08_04b_laporan_utang_ap),
        ("08_04c_laporan_piutang_ar", "8. Laporan-laporan", "Laporan Piutang Dagang Konsumen (AR)",
         "Memantau tagihan penjualan kredit pelanggan member, angsuran yang diterima, dan status pelunasan.", pg_08_04c_laporan_piutang_ar),
        ("08_04d_laporan_rekap_ppn", "8. Laporan-laporan", "Laporan Rekapitulasi PPN & e-Faktur Pajak",
         "Rekapitulasi PPN Keluaran, PPN Masukan, dan selisih kurang/lebih bayar masa pajak siap ekspor e-Faktur.", pg_08_04d_laporan_rekap_ppn),
        ("08_05_laporan_saldo_stok", "8. Laporan-laporan", "Laporan Saldo, Kartu Stok & Rekap Mutasi (LPPTK)",
         "Eksplorasi 3 tab persediaan: Posisi Saldo & Nilai Aset, Kartu Stok historis per barang, dan Rekap Mutasi LPPTK.", pg_08_05_laporan_saldo_stok),
        ("08_06_laporan_hasil_kkso", "8. Laporan-laporan", "Laporan Hasil Stock Opname (KKSO)",
         "Menelusuri arsip hasil pelaksanaan Stock Opname toko, varian selisih, berita acara, dan log revisi hitung ulang.", pg_08_06_laporan_hasil_kkso),
        ("08_07_laporan_keuangan", "8. Laporan-laporan", "Laporan Keuangan (Neraca, LR, Ekuitas, Arus Kas, CALK)",
         "Membaca laporan keuangan backoffice yang tersusun otomatis dari Buku Besar meliputi Neraca, Laba Rugi, Ekuitas, Arus Kas, & Neraca Saldo.", pg_08_07_laporan_keuangan),
        ("08_08_laporan_pareto_abc", "8. Laporan-laporan", "Laporan Analisis Pareto ABC & Kontribusi Margin",
         "Peringkat barang Kelas A, B, C berdasar kontribusi omset 80% toko serta persentase margin keuntungannya.", pg_08_08_laporan_pareto_abc),
        ("08_09_laporan_barang_mati", "8. Laporan-laporan", "Laporan Barang Mati & Slow-Moving",
         "Mendeteksi produk lambat laku yang menahan modal kerja di rak beserta usia hari sejak transaksi terakhir.", pg_08_09_laporan_barang_mati),
        ("08_10_laporan_audit_kasir", "8. Laporan-laporan", "Laporan Audit Kinerja Kasir & Anomali Transaksi",
         "Evaluasi ketelitian kas laci, frekuensi void, dan retur per kasir untuk pengawasan loss prevention.", pg_08_10_laporan_audit_kasir),
        ("08_10b_laporan_pembatalan_pos", "8. Laporan-laporan", "Laporan Pembatalan Item & Keranjang POS",
         "Log audit penghapusan item dan pembatalan keranjang kasir terfilter alasan, tanggal, & kasir.", pg_08_10b_laporan_pembatalan_pos),
        ("08_11_laporan_absensi", "8. Laporan-laporan", "Laporan Rekapitulasi Absensi & Kehadiran Karyawan",
         "Rekapitulasi jumlah hadir, telat, izin, cuti, & lembur seluruh karyawan siap ekspor Excel untuk penggajian.", pg_08_11_laporan_absensi),
        ("08_12_pusat_keputusan_owner", "8. Laporan-laporan", "Pusat Keputusan Owner",
         "Ringkasan analisis target penjualan, promo, jadwal staf, & efisiensi biaya operasional toko.", pg_08_12_pusat_keputusan_owner),
        # 9. Pengaturan (8)
        ("09_01_profil_toko", "9. Pengaturan", "Profil Toko & Logo Cabang",
         "Mengatur nama usaha, alamat cabang, telepon, & unggah logo resmi yang tampil di aplikasi, struk, dan ID Card.", pg_09_01_profil_toko),
        ("09_02_tampilan_nota_struk", "9. Pengaturan", "Tampilan Nota Struk Thermal",
         "Menyesuaikan ukuran kertas struk 58mm/80mm, opsi barcode, serta pratinjau langsung catatan kaki struk belanja.", pg_09_02_tampilan_nota_struk),
        ("09_03_konfigurasi_station", "9. Pengaturan", "Konfigurasi Station POS & Hardware",
         "Melihat deteksi IP LAN komputer kasir, printer thermal lokal, scanner barcode, dan daftar register station POS.", pg_09_03_konfigurasi_station),
        ("09_04_hak_akses_rbac", "9. Pengaturan", "Hak Akses & Pengguna (RBAC)",
         "Mengelola akun staf, unggah foto profil karyawan 6x8 di form pengguna, serta checklist 52 hak akses per role.", pg_09_04_hak_akses_rbac),
        ("09_05_bot_telegram", "9. Pengaturan", "Konfigurasi Bot Telegram",
         "Mengatur token Bot Telegram, Chat ID penerima, serta jenis notifikasi otomatis ke ponsel pemilik toko.", pg_09_05_bot_telegram),
        ("09_06_koneksi_database", "9. Pengaturan", "Koneksi Database MySQL",
         "Mengatur alamat host server MySQL, kredensial, dan melakukan uji koneksi dual-engine server-lokal.", pg_09_06_koneksi_database),
        ("09_07_backup_restore", "9. Pengaturan", "Backup & Restore Database",
         "Melakukan cadangan data manual SQL/SQLite, memverifikasi restore dengan checksum SHA-256, & penjadwalan otomatis.", pg_09_07_backup_restore),
        ("09_08_reset_database", "9. Pengaturan", "Reset Database Toko Baru (Khusus Admin)",
         "Memahami mekanisme pengamanan berlapis password Admin & konfirmasi kata kunci pada fitur reset database.", pg_09_08_reset_database),
        # 10. About (3)
        ("10_01_tentang_tokoku", "10. About", "Tentang Aplikasi TOKOKU POS",
         "Melihat versi rilis aplikasi desktop TOKOKU POS, informasi stasiun aktif, serta status lisensi sistem.", pg_10_01_tentang_tokoku),
        ("10_02_tombol_pintas", "10. About", "Tombol Pintas Keyboard Kasir",
         "Panduan cepat daftar shortcut keyboard kasir F1–F12 serta kombinasi Ctrl+B dan Ctrl+L untuk kerja cepat.", pg_10_02_tombol_pintas),
        ("10_03_pemantau_log", "10. About", "Pemantau Log Aktivitas Program",
         "Memantau catatan aktivitas program real-time dan simulasi pencarian kata kunci log langsung di layar.", pg_10_03_pemantau_log),
    ]
