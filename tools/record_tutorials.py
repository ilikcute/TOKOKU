"""
Generator 10 Video Tutorial Lengkap Aplikasi Desktop TOKOKU POS per Kelompok Menu.
Penggunaan:
  python tools/record_tutorials.py --only 01_aplikasi   # rekam 1 sampel modul dulu
  python tools/record_tutorials.py                      # rekam seluruh 10 modul + panduan
"""

from __future__ import annotations

import argparse
import json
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


def _walk_widgets(root):
    if root is None:
        return
    yield root
    try:
        for ch in root.winfo_children():
            yield from _walk_widgets(ch)
    except Exception:
        pass


def _pump_until(ctx, predicate, max_sec: float = 4.0, step: float = 0.08) -> bool:
    deadline = time.time() + max_sec
    while time.time() < deadline:
        try:
            if predicate():
                ctx.pump(0.15)
                return True
        except Exception:
            pass
        ctx.pump(step)
    return False


def _select_row(tree, idx: int = 0):
    if tree is None:
        return None
    try:
        rows = tree.get_children()
        if not rows:
            return None
        target_idx = idx if 0 <= idx < len(rows) else (len(rows) - 1 if idx < 0 else 0)
        iid = rows[target_idx]
        tree.selection_set(iid)
        tree.focus(iid)
        tree.see(iid)
        return iid
    except Exception:
        return None


def _find_widget_by_text(root, substr: str):
    key = substr.lower()
    for w in _walk_widgets(root):
        try:
            txt = str(w.cget("text"))
            if key in txt.lower():
                return w
        except Exception:
            continue
    return None


def _find_view_in_top(top, attr_hint: str = ""):
    if top is None:
        return None
    for w in _walk_widgets(top):
        if w is not top and (not attr_hint or hasattr(w, attr_hint)):
            if hasattr(w, "tree") or hasattr(w, "notebook") or hasattr(w, "load_data"):
                return w
    return top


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


def _launch_main_window(port: int, tut_ctx: dict):
    import tkinter.messagebox as mb
    import desktop.config as d_cfg
    from desktop.api_client import api_client

    # Jaga station_config.json & cegah kebocoran token/HWID/kredensial lokal di layar tutorial
    d_cfg.save_client_config = lambda *a, **kw: True
    d_cfg.client_config["server_url"] = f"http://127.0.0.1:{port}"
    d_cfg.client_config["idle_timeout_seconds"] = 0
    d_cfg.client_config["store_id"] = tut_ctx.get("store_id", 1)
    d_cfg.client_config["telegram_bot_token"] = ""
    d_cfg.client_config["telegram_chat_ids"] = []
    api_client.base_url = f"http://127.0.0.1:{port}"

    # Sanitasi info lisensi/HWID & config sensitif (.env/token) agar tidak tampil di video tutorial
    import desktop.license_core as lic_core
    import desktop.secrets_store as sec_store
    import desktop.telegram_notifier as tg_not
    import desktop.views.activation_dialog as act_dlg
    import desktop.views.database_config_dialog as db_cfg_dlg
    for _fn in list(dir(tg_not)):
        if _fn.startswith("send_") and callable(getattr(tg_not, _fn, None)):
            setattr(tg_not, _fn, lambda *a, **kw: False)
    demo_lic = {
        "status": "TRIAL", "days_remaining": 30, "hwid": "HW-DEMO-0001",
        "serial": "", "customer_name": tut_ctx.get("store_name", "TOKOKU NUSANTARA"), "phone": "024-3551234",
    }
    lic_core.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    lic_core.check_license_status = lambda: dict(demo_lic)
    lic_core.read_license_backup = lambda: None
    act_dlg.get_machine_hardware_id = lambda: "HW-DEMO-0001"
    act_dlg.check_license_status = lambda: dict(demo_lic)
    act_dlg.read_license_backup = lambda: None
    sec_store.load_encrypted_token = lambda: ""
    db_cfg_dlg.parse_database_url = lambda: {
        "host": "127.0.0.1", "port": "3306", "database": "pos_inventory_demo",
        "user": "tokoku_demo", "password": "",
    }
    db_cfg_dlg.read_current_database_url = lambda: "mysql+pymysql://tokoku_demo@127.0.0.1:3306/pos_inventory_demo"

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
    # Tunggu lazy view build selesai agar win.views.get(...) di skenario tutorial tidak mengembalikan None
    _orig_switch = win.switch_to_tab

    def _sync_switch(tab_name, on_ready=None):
        _orig_switch(tab_name, on_ready=on_ready)
        if hasattr(win.views, "is_instantiated") and tab_name in win.views:
            deadline = time.time() + 6.0
            while time.time() < deadline and not win.views.is_instantiated(tab_name):
                try:
                    win.update()
                except Exception:
                    break
                time.sleep(0.03)
            for _ in range(3):
                try:
                    win.update()
                except Exception:
                    break
                time.sleep(0.02)

    win.switch_to_tab = _sync_switch
    win.update()
    return win


def build_chapters(win):
    """Definisikan skenario terurut untuk seluruh 10 kelompok Menu TOKOKU."""

    def ch_01_aplikasi(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        dash = win.views.get("dashboard")
        _pump_until(ctx, lambda: bool(getattr(dash, "cards", None)), 4.0)
        try:
            dash.canvas_bg.yview_moveto(0.0)
        except Exception:
            pass

        ctx.beat(
            "Antarmuka Utama TOKOKU POS (Overview)",
            "Selamat datang di tutorial aplikasi TOKOKU POS. Halaman awal menampilkan bilah sepuluh menu utama dari Aplikasi hingga About, identitas cabang aktif, serta ringkasan kinerja harian.",
            "Tampilan utama TOKOKU POS: menu atas A–J, header toko, dan Dashboard operasional.",
            target=None, zoom=1.0, highlight=False, settle=0.6,
        )

        ctx.beat(
            "Bilah Header, Menu Utama & Status Shift Real-Time",
            "Perhatikan bagian atas layar: terdapat sepuluh kelompok menu utama, alamat toko aktif, jam Waktu Indonesia Barat, tombol Siaga cepat, serta indikator Shift dan Terminal POS.",
            "Zoom header: profil cabang, jam WIB, indikator shift aktif & terminal POS.",
            target=win.header, zoom=1.42, highlight=True, settle=0.45,
        )

        # Ganti filter periode Dashboard ke Minggu Ini lalu kembali ke Hari Ini untuk memperlihatkan interaktivitas KPI
        week_btn = (getattr(dash, "period_buttons", {}) or {}).get("week")
        today_btn = (getattr(dash, "period_buttons", {}) or {}).get("today")
        if hasattr(dash, "_set_period") and week_btn is not None:
            dash._set_period("week")
            ctx.pump(0.55)
        kpi_box = week_btn.master if week_btn is not None else getattr(dash, "lbl_kpi_title", dash)
        kpi_cards = list((getattr(dash, "cards", {}) or {}).values())
        kpi_target = [kpi_box, *kpi_cards] if kpi_cards else dash
        ctx.beat(
            "Filter Periode & Pantau Kartu KPI Omset",
            "Gunakan tombol pilihan periode di Dashboard untuk membandingkan kinerja Hari Ini, Minggu Ini, atau Bulan Ini. Kartu KPI langsung memperbarui omset, margin, jumlah struk, dan nilai laci.",
            "Pilih rentang waktu KPI (Hari Ini / Minggu Ini / Bulan Ini) untuk melihat ringkasan omset.",
            target=kpi_target, zoom=1.35, click=True, highlight=True, settle=0.45,
        )
        if hasattr(dash, "_set_period") and today_btn is not None:
            dash._set_period("today")
            ctx.pump(0.45)

        # Gulir sedikit agar Pintasan Cepat & Grafik terlihat jelas
        try:
            dash.canvas_bg.yview_moveto(0.28)
        except Exception:
            pass
        ctx.pump(0.4)
        chart_target = getattr(dash, "chart_box", None) or dash
        ctx.beat(
            "8 Kartu Pintasan Cepat & Grafik Tren Penjualan",
            "Di bagian tengah tersedia delapan kartu pintasan ke fitur harian seperti Kasir POS, Retur, Shift, hingga Promosi, beserta grafik tren penjualan tujuh hari dan kategori terlaris.",
            "Zoom Grafik Tren Penjualan & Pintasan Cepat operasional tanpa membuka dropdown menu.",
            target=chart_target, zoom=1.38, click=True, highlight=True, settle=0.45,
        )

        # Aktifkan Mode Siaga [Ctrl+L]
        win.enter_standby_mode()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        st_dlg = _find_first_toplevel(win)
        st_target = [getattr(st_dlg, "ent_password", None), getattr(st_dlg, "btn_unlock", None)] if st_dlg else None
        ctx.beat(
            "Mode Siaga Terminal Kasir [Ctrl+L]",
            "Saat kasir meninggalkan meja sebentar, tekan Ctrl L atau klik tombol Siaga untuk mengunci layar. Masukkan kata sandi akun aktif untuk membuka kembali tanpa memutus shift.",
            "Layar Siaga [Ctrl+L]: ketik password lalu klik Buka Kunci untuk lanjut bertugas.",
            target=st_target if all(st_target or []) else st_dlg, zoom=1.48, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        # Aktivasi Aplikasi & Ganti Kasir
        win._open_activation_dialog(is_mandatory=False)
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        act_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Aktivasi Lisensi & Manajemen Sesi Aplikasi",
            "Pada menu Aplikasi juga tersedia jendela Aktivasi untuk mengecek Hardware ID dan mengimpor file lisensi resmi, selain menu Logout Ganti Kasir serta Keluar aplikasi.",
            "Cek Hardware ID, masa aktif lisensi, atau impor file .lic pada jendela Aktivasi.",
            target=getattr(act_dlg, "status_card", act_dlg), zoom=1.42, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        ctx.beat(
            "Ringkasan Menu Aplikasi",
            "Semua kontrol utama, navigasi cepat, kunci terminal, dan sesi pengguna dapat diakses langsung dari Menu Aplikasi dan Dashboard utama.",
            "Navigasi Dashboard lengkap & siap melanjutkan ke siklus Penjualan harian.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )
        _close_extra_windows(win)

    def ch_02_penjualan(ctx):
        import tkinter as tk
        from tkinter import ttk

        _close_extra_windows(win)
        win.switch_to_tab("shift")
        sh_v = win.views.get("shift")
        _pump_until(ctx, lambda: bool(getattr(sh_v, "shift_history", None)), 4.0)

        ctx.beat(
            "Manajemen Shift Kasir (Overview)",
            "Di menu Penjualan, operasional harian dimulai dari halaman Shift Kasir. Layar ini memantau status shift aktif, ringkasan uang laci, tombol aksi shift, serta tabel riwayat shift.",
            "Layar utama Shift Kasir: status shift aktif, kas laci, aksi BKM/BKK, & riwayat shift.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )

        # Zoom-in ke kartu metrik kas & metode bayar
        sh_metrics = getattr(sh_v, "metrics_frame", None) or getattr(sh_v, "active_frame", sh_v)
        ctx.beat(
            "Pantau Modal Awal & Kas Laci Real-Time",
            "Perhatikan panel status dan ringkasan di atas: sistem menghitung otomatis modal awal, total penjualan tunai maupun non-tunai, serta estimasi uang fisik yang seharusnya ada di laci.",
            "Zoom metrik shift: pantau modal float, penjualan tunai/QRIS, dan target kas laci.",
            target=sh_metrics, zoom=1.55, highlight=True, settle=0.45,
        )

        # Buka & isi form nyata Mutasi Kas Keluar (BKK)
        sh_v.open_cash_movement_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        bkk_dlg = _find_first_toplevel(win)
        bkk_save = None
        if bkk_dlg is not None:
            combos = [w for w in _walk_widgets(bkk_dlg.card_container) if isinstance(w, ttk.Combobox)]
            entries = [
                w for w in _walk_widgets(bkk_dlg.card_container)
                if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)
            ]
            buttons = [w for w in _walk_widgets(bkk_dlg.bottom_bar) if hasattr(w, "invoke")]
            if combos:
                combos[0].set("Pembelian Plastik Kresek, Lakban & Kertas Thermal")
            if len(entries) >= 3:
                entries[0].focus_set()
                entries[0].delete(0, "end")
                entries[0].insert(0, "35000")
                entries[0].event_generate("<KeyRelease>")
                ctx.pump(0.1)
                entries[1].delete(0, "end")
                entries[1].insert(0, "Toko ATK Jaya")
                entries[2].delete(0, "end")
                entries[2].insert(0, "Beli 3 roll kertas struk thermal 80mm")
            bkk_save = buttons[-1] if buttons else None

        ctx.beat(
            "Isi Form Kas Keluar / Kas Masuk (BKK/BKM)",
            "Klik Catat Kas Masuk atau Keluar bila ada pengeluaran kecil non-penjualan. Pilih kategori pengeluaran, ketik nominal tiga puluh lima ribu rupiah, isi penerima serta keterangannya.",
            "Isi tipe arus kas, kategori, nominal (format Rp otomatis), penerima & catatan.",
            target=getattr(bkk_dlg, "card_container", bkk_dlg), zoom=1.45, click=True, highlight=True, settle=0.5,
        )
        if bkk_save is not None:
            ctx.beat(
                "Simpan Mutasi & Cetak Slip Bukti Kas",
                "Setelah data lengkap, klik Simpan Kas Keluar untuk memotong saldo kas laci secara resmi.",
                "Klik Simpan Kas Keluar: saldo kas laci otomatis diperbarui dan tercatat.",
                target=bkk_save, zoom=1.85, click=True, highlight=True, settle=0.35,
            )
            try:
                bkk_save.invoke()
            except Exception:
                pass
            _pump_until(
                ctx,
                lambda: (_find_first_toplevel(win) is not None and _find_first_toplevel(win) is not bkk_dlg),
                4.0,
            )
            v_dlg = _find_first_toplevel(win)
            if v_dlg is not None and v_dlg is not bkk_dlg:
                ctx.beat(
                    "Pratinjau Slip Thermal Bukti Kas (BKK)",
                    "Sistem langsung menghasilkan slip Bukti Kas Keluar bernomor urut lengkap dengan keterangan transaksi yang siap dicetak pada printer kasir.",
                    "Slip voucher BKK bernomor resmi terbentuk otomatis untuk arsip laci kasir.",
                    target=v_dlg, zoom=1.35, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)
        ctx.pump(0.4)

        # Zoom-in ke Riwayat Shift & tampilkan X-Report nyata
        first_sh = sh_v.tree_history.get_children()
        if first_sh:
            sh_v.tree_history.selection_set(first_sh[0])
            sh_v.tree_history.focus(first_sh[0])
        ctx.beat(
            "Riwayat Shift & Cetak X-Report Sementara",
            "Pada tabel riwayat shift di bagian bawah, pilih baris shift lalu klik Cetak X-Report Shift untuk memeriksa rincian pemasukan tanpa menutup shift.",
            "Pilih baris pada Riwayat Shift untuk meninjau rincian penjualan atau X-Report.",
            target=sh_v.tree_history, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if first_sh:
            sh_v._view_selected_x_report()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            x_dlg = _find_first_toplevel(win)
            if x_dlg is not None:
                ctx.beat(
                    "Hasil Laporan X-Report Shift Kasir",
                    "Inilah laporan X-Report lengkap yang merangkum modal awal, total penjualan tiap metode bayar, mutasi kas BKM BKK, hingga total kas diharapkan.",
                    "X-Report merangkum omset per metode bayar dan rekonsiliasi saldo kas sementara.",
                    target=x_dlg, zoom=1.35, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # Masuk Layar Transaksi Kasir POS [F1]
        win.switch_to_tab("pos")
        pos_v = win.views.get("pos")
        _pump_until(
            ctx,
            lambda: bool(getattr(pos_v, "products", None) and getattr(pos_v, "active_promotions", None)),
            5.0,
        )
        try:
            pos_v.cart.clear()
            pos_v.render_cart()
        except Exception:
            pass

        ctx.beat(
            "Layar Transaksi Kasir POS [F1] (Overview)",
            "Tekan F1 untuk masuk ke layar kasir penuh. Sisi kiri menampilkan daftar promo toko, keranjang belanja, dan kolom scan barang; sisi kanan memuat data pelanggan, alat bayar, serta rincian tagihan.",
            "Layar POS [F1]: Promo & Keranjang Belanja (kiri) + Pelanggan & Pembayaran (kanan).",
            target=None, zoom=1.0, highlight=False, settle=0.6,
        )

        # Simulasikan scan nyata termasuk item promo Beli 3 Teh Botol Gratis 1 Indomie
        scan_ent = getattr(pos_v, "ent_scan", None)
        if scan_ent is not None and pos_v.products:
            for sm_bc in ("8992388110013", "8992388110013", "8992388110013", "8992745100010"):
                scan_ent.delete(0, "end")
                scan_ent.insert(0, sm_bc)
                pos_v._on_enter_pressed()
                ctx.pump(0.35)
        _pump_until(ctx, lambda: len(getattr(pos_v, "cart", [])) >= 3, 4.0)
        ctx.pump(0.5)

        ctx.beat(
            "Scan Barcode / Cari Barang [F2]",
            "Arahkan scanner barcode atau ketik kode PLU di kolom Barang F2 lalu tekan Enter. Anda juga dapat menekan F1 untuk pencarian katalog lebih luas atau tombol tambah kurang kuantitas.",
            "Scan barcode ke kolom Barang [F2] + tekan Enter; tersedia juga [+] [-] Qty & [F1] Cari.",
            target=pos_v.row_input, zoom=1.85, click=True, highlight=True, settle=0.4,
        )

        ctx.beat(
            "Keranjang Belanja & Promo BOGO Otomatis",
            "Perhatikan daftar keranjang belanja: saat tiga Teh Botol Sosro ter-scan, promo Beli Tiga Gratis Satu aktif otomatis dengan baris hadiah Indomie Gratis berwarna hijau.",
            "Promo Beli 3 Gratis 1 aktif otomatis (baris hijau) dan qty/subtotal langsung terhitung.",
            target=[pos_v.frame_promo, pos_v.cart_tree], zoom=1.32, highlight=True, settle=0.5,
        )

        totals_card = pos_v.lbl_grand_total.master.master
        ctx.beat(
            "Perhitungan Subtotal, Diskon & Total Tagihan",
            "Di sisi kanan, panel Rincian Tagihan menampilkan subtotal belanja, potongan diskon, pajak bila berlaku, serta total akhir yang harus dibayar pelanggan secara langsung.",
            "Zoom panel kanan: Subtotal, Potongan Diskon, DPP/PPN, dan Total Tagihan real-time.",
            target=totals_card, zoom=1.75, highlight=True, settle=0.45,
        )

        # Demo Pembayaran QRIS Dinamis [F8]
        pos_v.set_payment_method("QRIS")
        _pump_until(
            ctx,
            lambda: bool(getattr(pos_v, "_inline_qris_photo", None) or pos_v.frame_qris_qr_box.winfo_ismapped()),
            3.0,
        )
        ctx.beat(
            "Pilih Metode Non-Tunai QRIS [F8]",
            "Bila pembeli membayar lewat QRIS, tekan F8 atau klik tombol QRIS. Sistem langsung memunculkan kode QR dinamis sesuai nominal tagihan dan menyediakan kolom referensi transaksi.",
            "Metode QRIS [F8]: kode QR tagihan dinamis tampil otomatis siap dipindai pelanggan.",
            target=pos_v.frame_noncash_input.master, zoom=1.75, click=True, highlight=True, settle=0.5,
        )

        # Kembali ke TUNAI [F4], pilih Uang Cepat 50rb & cek Kembalian
        pos_v.set_payment_method("CASH")
        pos_v._apply_quick_cash(50000)
        ctx.pump(0.4)
        ctx.beat(
            "Pembayaran Tunai [F4], Tombol Cepat & Kembalian",
            "Untuk pembayaran tunai, tekan F4, ketik nominal uang diterima atau klik tombol cepat lima puluh ribu rupiah. Kotak hijau di bawah langsung menghitung besar uang kembalian.",
            "Input tunai atau klik nominal cepat (50rb); kotak Kembalian hijau terhitung otomatis.",
            target=[pos_v.frame_cash_input, pos_v._box_change], zoom=1.75, click=True, highlight=True, settle=0.45,
        )

        # Eksekusi Checkout [F12] & tampilkan Modal Kembalian Besar
        ctx.beat(
            "Proses Bayar & Cetak Struk [F12]",
            "Setelah uang diterima sesuai, tekan F12 atau klik tombol hijau Bayar dan Cetak Struk untuk menyelesaikan transaksi dan mencetak nota kasir.",
            "Klik Bayar & Cetak Struk [F12]: stok terpotong & struk thermal tercetak otomatis.",
            target=pos_v.btn_execute_pay, zoom=1.85, click=True, highlight=True, settle=0.35,
        )
        pos_v._do_execute_checkout()
        _pump_until(
            ctx,
            lambda: (not getattr(pos_v, "is_checking_out", False) and _find_first_toplevel(win) is not None),
            6.0,
        )
        demo_trx_no = getattr(pos_v, "last_transaction_no", None)
        chg_dlg = _find_first_toplevel(win)
        if chg_dlg is not None:
            ctx.beat(
                "Layar Kembalian Kasir & Saran Pecahan",
                "Usai pembayaran tunai, jendela kembalian tampil berukuran besar lengkap dengan saran lembar uang pecahan dari laci agar kasir tidak salah memberi kembalian.",
                "Modal kembalian font besar + saran pecahan uang di laci; tekan Enter/Esc untuk lanjut.",
                target=chg_dlg, zoom=1.42, highlight=True, settle=0.45,
            )
        _close_extra_windows(win)
        win.close_pos_view()
        ctx.pump(0.5)

        # Tampilkan dialog Tutup Shift [F7] & hitung kas fisik tanpa mengakhiri shift
        win.switch_to_tab("shift")
        ctx.pump(0.5)
        sh_v.open_close_shift_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 4.0)
        close_dlg = _find_first_toplevel(win)
        if close_dlg is not None:
            try:
                exp_val = float(
                    (win.active_shift or {}).get(
                        "expected_cash_drawer",
                        (win.active_shift or {}).get("expected_cash_in_drawer", 500000),
                    ) or 500000
                )
                entries_c = [
                    w for w in _walk_widgets(close_dlg.card_container)
                    if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)
                ]
                if entries_c:
                    val_str = f"{exp_val:.2f}".replace(".", ",") if abs(exp_val - round(exp_val)) > 0.001 else str(int(round(exp_val)))
                    entries_c[0].delete(0, "end")
                    entries_c[0].insert(0, val_str)
                    entries_c[0].event_generate("<KeyRelease>")
            except Exception:
                pass
            ctx.beat(
                "Tutup Shift & Rekonsiliasi Kas Laci [F7]",
                "Di akhir jam kerja, buka Tutup Shift lalu masukkan total hasil hitung uang fisik laci. Sistem otomatis membandingkan dengan target kas dan menampilkan selisih kurang, lebih, atau klop.",
                "Input uang fisik laci di akhir shift: selisih kas tampil otomatis sebelum X-Report dicetak.",
                target=getattr(close_dlg, "card_container", close_dlg), zoom=1.40, highlight=True, settle=0.5,
            )
        _close_extra_windows(win)
        ctx.pump(0.4)

        # Buka Retur Penjualan [F6] & jalankan proses retur nyata atas nota hasil checkout tadi
        win.switch_to_tab("sales_return")
        ret_v = win.views.get("sales_return")
        ctx.pump(0.6)
        ctx.beat(
            "Retur Penjualan Konsumen [F6] (Overview)",
            "Jika pembeli mengembalikan barang, buka menu Retur Penjualan atau tekan F6. Pada halaman ini kasir mencari nomor nota asal, mencentang barang retur, lalu memproses refund.",
            "Halaman Retur Penjualan [F6]: cari nota struk, pilih barang & qty, lalu proses refund.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )

        # Cari nomor struk transaksi hasil checkout tadi (atau fallback transaksi terbaru dari API)
        if not demo_trx_no:
            try:
                from desktop.api_client import api_client
                hist = api_client.get_pos_history(limit=1)
                rows = hist.get("items", []) if isinstance(hist, dict) else (hist or [])
                if rows:
                    demo_trx_no = rows[0].get("transaction_no")
            except Exception:
                demo_trx_no = None

        if demo_trx_no:
            ret_v.ent_trx_no.delete(0, "end")
            ret_v.ent_trx_no.insert(0, demo_trx_no)
            ctx.beat(
                "Cari Nomor Struk Transaksi Asal",
                "Ketik atau scan nomor nota transaksi asal pada kotak pencarian di atas lalu klik Cari Nota untuk memuat rincian belanjaan pelanggan.",
                "Masukkan nomor nota transaksi asal (hasil checkout barusan) lalu klik Cari Nota.",
                target=[ret_v.ent_trx_no, ret_v.btn_search], zoom=1.65, click=True, highlight=True, settle=0.4,
            )
            ret_v._do_search_transaction()
            _pump_until(ctx, lambda: bool(ret_v.tree.get_children()), 4.5)

            ret_rows = ret_v.tree.get_children()
            if ret_rows:
                # Pilih item berbayar non-hadiah (mis. Chitato baris ke-2) & centang untuk diretur
                target_iid = ret_rows[1] if len(ret_rows) >= 2 else ret_rows[0]
                ret_v.tree.selection_set(target_iid)
                ret_v.tree.focus(target_iid)
                ret_v._toggle_selected_item()
                ctx.pump(0.3)

                ctx.beat(
                    "Pilih Barang & Kuantitas Retur",
                    "Centang item yang dikembalikan pembeli pada tabel dengan klik dua kali atau spasi, lalu sesuaikan kuantitas retur agar tidak melebihi pembelian awal.",
                    "Centang item retur pada tabel dan atur Qty Retur; total refund langsung terhitung.",
                    target=ret_v.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
                )

                ret_v.cb_reason.set("Kemasan Bocor / Pecah")
                ret_v.ent_notes.delete(0, "end")
                ret_v.ent_notes.insert(0, "Kemasan rusak saat diterima pembeli")
                ctx.pump(0.3)

                ctx.beat(
                    "Tentukan Alasan, Metode Refund & Proses Retur",
                    "Pilih alasan retur dan metode pengembalian dana tunai atau non-tunai, pastikan total refund sesuai, kemudian klik Proses Retur untuk mengembalikan stok dan mencatat kas refund.",
                    "Pilih alasan & metode refund, cek Total Refund, lalu klik Proses Retur.",
                    target=[ret_v.cb_refund_method, ret_v.lbl_total_refund.master, ret_v.btn_submit_return],
                    zoom=1.65, click=True, highlight=True, settle=0.45,
                )
                ret_v._submit_return()
                _pump_until(ctx, lambda: str(ret_v.btn_submit_return.cget("state")) == "normal", 5.0)
                ctx.pump(0.5)

        ctx.beat(
            "Siklus Menu Penjualan Selesai",
            "Demikian alur lengkap Menu Penjualan mulai dari pemantauan Shift, BKK, transaksi POS dengan promo dan pembayaran, hingga Retur Penjualan yang terhubung otomatis dengan stok dan pembukuan.",
            "Seluruh transaksi Shift, POS, Struk, dan Retur Penjualan tercatat sinkron di sistem.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.6,
        )
        _close_extra_windows(win)

    def ch_03_operasional(ctx):
        import tkinter as tk
        from tkinter import ttk

        _close_extra_windows(win)

        # 1. Stock Opname Fisik (KKSO)
        win.switch_to_tab("inventory")
        inv_v = win.views.get("inventory")
        _pump_until(ctx, lambda: bool(inv_v.tree.get_children()), 4.0)
        ctx.beat(
            "Modul Operasional Toko — Stock Opname (Overview)",
            "Menu Operasional mencakup manajemen inventori, cetak label rak, barcode produk, hingga seluruh modul kepegawaian HRIS. Kita awali dari Inventori dan Stock Opname fisik KKSO.",
            "Layar Manajemen Inventori & Stock Opname: pantau stok gudang/display dan sesi KKSO aktif.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        inv_banner = getattr(inv_v, "kkso_banner_frame", None) or getattr(inv_v, "btn_kkso_count", inv_v)
        ctx.beat(
            "Pantau Sesi KKSO Aktif & Saldo Rak/Gudang",
            "Pada bagian atas tampil status sesi Stock Opname KKSO aktif, sementara tabel memantau stok gudang, stok display, dan status aman atau menipis per produk.",
            "Status sesi KKSO aktif & ringkasan posisi stok gudang maupun rak display.",
            target=inv_banner, zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        if getattr(inv_v, "active_kkso", None) and hasattr(inv_v, "open_active_kkso_count"):
            inv_v.open_active_kkso_count()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            kkso_dlg = _find_first_toplevel(win)
            if kkso_dlg is not None:
                _pump_until(ctx, lambda: bool(getattr(getattr(kkso_dlg, "tree", None), "get_children", lambda: [])()), 3.5)
                if hasattr(kkso_dlg, "tree"):
                    _select_row(kkso_dlg.tree, 0)
                ctx.beat(
                    "Kertas Kerja Stock Opname (Input Hitung Fisik)",
                    "Di lembar kerja KKSO, pilih barang atau scan barcode, masukkan hasil hitung fisik stok display serta gudang belakang, lalu simpan agar selisih tercatat otomatis.",
                    "Input hasil hitung fisik display & gudang pada sesi KKSO aktif secara real-time.",
                    target=getattr(kkso_dlg, "ent_disp_qty", kkso_dlg), zoom=1.45, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 2. Cetak Price Tag (Label Rak)
        win.switch_to_tab("pricetag")
        pt_v = win.views.get("pricetag")
        _pump_until(ctx, lambda: bool(pt_v.tree.get_children()), 4.0)
        if hasattr(pt_v, "_select_all"):
            pt_v._select_all()
            ctx.pump(0.35)
        ctx.beat(
            "Antrean Cetak Price Tag (Label Harga Rak)",
            "Setiap perubahan harga jual atau promo aktif masuk ke Antrean Price Tag. Centang item pada daftar sebelah kiri agar label siap cetak langsung tersusun di pratinjau.",
            "Centang antrean perubahan harga/promo di tabel untuk memicu pratinjau label rak.",
            target=pt_v.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        pt_preview = getattr(pt_v, "preview_canvas", None) or getattr(pt_v, "paper_workspace", pt_v)
        ctx.beat(
            "Pratinjau Label Harga Rak & Cetak Thermal/A4",
            "Di sisi kanan terlihat mockup label harga lengkap dengan harga normal, harga promo coret, periode berlaku, dan barcode rak yang siap dicetak ke printer label atau kertas A4.",
            "Zoom pratinjau kartu Price Tag lengkap dengan promo coret & barcode siap cetak.",
            target=pt_preview, zoom=1.48, highlight=True, settle=0.45,
        )

        # 3. Cetak Barcode Produk & Handbook Kasir
        win.switch_to_tab("barcode_print")
        bp_v = win.views.get("barcode_print")
        _pump_until(ctx, lambda: bool(getattr(bp_v, "products", None)), 4.0)
        if hasattr(bp_v, "_add_product_to_queue") and getattr(bp_v, "products", None):
            try:
                bp_v._add_product_to_queue(bp_v.products[0], qty=4)
                ctx.pump(0.35)
            except Exception:
                pass
        bp_left = getattr(bp_v, "notebook", bp_v)
        ctx.beat(
            "Cetak Stiker Barcode & Handbook Meja Kasir",
            "Pada halaman Cetak Barcode, cari barang satuan atau batch per kategori, rak, maupun promo di sisi kiri, lalu tentukan jumlah stiker yang akan dicetak.",
            "Pilih produk eceran atau batch kategori/rak lalu tambahkan ke daftar cetak barcode.",
            target=bp_left, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        bp_right = getattr(bp_v, "paper_canvas", None) or bp_v
        ctx.beat(
            "Pratinjau Kertas Label Stiker / Katalog Barcode",
            "Sisi kanan memperlihatkan susunan stiker barcode beserta pilihan format kertas stiker atau Handbook katalog barang agar memudahkan kasir saat barang tanpa kemasan discan.",
            "Pratinjau tata letak stiker barcode siap cetak ke printer TSPL atau kertas A4.",
            target=bp_right, zoom=1.45, highlight=True, settle=0.45,
        )

        # 4. Jadwal Kerja Karyawan (Shift Roster)
        win.switch_to_tab("employee_schedule")
        sch_v = win.views.get("employee_schedule")
        _pump_until(ctx, lambda: bool(sch_v.tree.get_children()), 4.0)
        ctx.beat(
            "Jadwal Kerja Karyawan (Shift Roster)",
            "Modul Jadwal Kerja mengatur pembagian shift Pagi, Siang, Malam, atau Libur per karyawan dalam rentang tanggal tertentu beserta deteksi bentrok jadwal atau cuti.",
            "Kelola tabel roster shift karyawan & pantau indikator ringkasan jadwal di bagian atas.",
            target=sch_v.tree, zoom=1.38, highlight=True, settle=0.45,
        )
        if hasattr(sch_v, "_open_batch_modal"):
            sch_v._open_batch_modal()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            sch_dlg = _find_first_toplevel(win)
            if sch_dlg is not None:
                ctx.beat(
                    "Isi Penjadwalan Batch Karyawan per Shift",
                    "Pilih toko, tentukan rentang tanggal dan preset jam shift, lalu centang satu atau banyak karyawan sekaligus untuk menerapkan jadwal dalam sekali klik.",
                    "Pilih shift preset, rentang tanggal, dan centang karyawan pada dialog Penjadwalan Batch.",
                    target=getattr(sch_dlg, "card_container", sch_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 5. Pengajuan Cuti, Izin, Sakit & Lembur
        win.switch_to_tab("employee_leave")
        lv_v = win.views.get("employee_leave")
        _pump_until(ctx, lambda: bool(lv_v.tree.get_children()), 4.0)
        if getattr(lv_v, "btn_tab_ot", None) is not None:
            lv_v.btn_tab_ot.invoke()
            ctx.pump(0.45)
        if getattr(lv_v, "btn_tab_leave", None) is not None:
            lv_v.btn_tab_leave.invoke()
            ctx.pump(0.45)
        ctx.beat(
            "Pengajuan Cuti, Izin, Sakit & Lembur (SPKL)",
            "Halaman ini memisahkan tab pengajuan Cuti atau Izin dan tab Surat Perintah Lembur. Supervisor dapat langsung menyetujui atau menolak pengajuan terpilih sambil memantau kuota cuti.",
            "Pantau kuota cuti, filter status pengajuan, serta setujui atau tolak dari tabel.",
            target=[getattr(lv_v, "btn_approve", lv_v.tree), lv_v.tree], zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        if hasattr(lv_v, "_open_create_modal"):
            lv_v._open_create_modal()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            lv_dlg = _find_first_toplevel(win)
            if lv_dlg is not None:
                ctx.beat(
                    "Form Pengajuan Cuti / Izin Baru",
                    "Klik Ajukan Cuti, pilih nama karyawan, jenis pengajuan, tanggal mulai hingga selesai, lampirkan surat pendukung bila ada, lalu klik Kirim Pengajuan.",
                    "Pilih staf, jenis cuti/izin, rentang tanggal, serta alasan pada form pengajuan.",
                    target=getattr(lv_dlg, "card_container", lv_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 6. Cetak ID Card Karyawan (ISO/KTP + Foto 6x8 + QR) Vertikal vs Horizontal
        win.switch_to_tab("employee_id_card")
        id_v = win.views.get("employee_id_card")
        _pump_until(ctx, lambda: bool(id_v.tree.get_children()), 4.0)
        _select_row(id_v.tree, 0)
        try:
            id_v._on_tree_select()
            ctx.pump(0.4)
        except Exception:
            pass
        id_card_box = getattr(id_v, "preview_card", id_v)
        ctx.beat(
            "Cetak ID Card Karyawan — Desain Vertikal (6x8 + QR)",
            "Pilih karyawan pada daftar sebelah kiri untuk mempratinjau kartu identitas berukuran standar ISO KTP lengkap dengan logo toko, foto enam kali delapan dari data pengguna, serta QR absensi.",
            "Pilih karyawan untuk melihat pratinjau ID Card vertikal berisi foto 6x8 dan QR Code unik.",
            target=id_card_box, zoom=1.68, click=True, highlight=True, settle=0.45,
        )
        try:
            orient_vals = list(id_v.cb_orientation.cget("values"))
            if len(orient_vals) >= 2:
                id_v.cb_orientation.set(orient_vals[1])
                id_v._on_layout_change()
                ctx.pump(0.45)
        except Exception:
            pass
        ctx.beat(
            "Ubah Orientasi ID Card (Horizontal) & Cetak Massal",
            "Anda dapat mengganti orientasi kartu menjadi Horizontal maupun mencetak beberapa karyawan sekaligus dalam lembar grid A4 atau printer kartu.",
            "Orientasi Horizontal ID Card + pilihan cetak tunggal atau lembar grid A4 massal.",
            target=getattr(id_v, "preview_card", id_v), zoom=1.68, click=True, highlight=True, settle=0.45,
        )

        # 7. Absensi Karyawan Scan QR
        win.switch_to_tab("attendance")
        att_v = win.views.get("attendance")
        _pump_until(ctx, lambda: bool(getattr(att_v, "users_data", None)), 4.0)
        try:
            demo_nik = next((u.get("nik") for u in att_v.users_data if u.get("username") == "spv1" and u.get("nik")), None)
            if not demo_nik and att_v.users_data:
                demo_nik = att_v.users_data[0].get("nik")
            if demo_nik:
                att_v.scan_var.set(str(demo_nik))
                att_v._on_scan_return()
                ctx.pump(0.75)
        except Exception:
            pass
        scan_box = [getattr(att_v, "ent_scan", att_v), getattr(att_v, "feedback_frame", att_v)]
        ctx.beat(
            "Presensi Real-Time dengan Scan QR / NIK Karyawan",
            "Pada layar Absensi, karyawan cukup memindai kode QR pada ID Card ke kolom scan F2. Kartu umpan balik di kanan langsung mengonfirmasi waktu masuk atau pulang beserta status ketepatan jam kerja.",
            "Scan QR ID Card di kolom F2: status hadir, keterlambatan, dan log langsung tercatat.",
            target=scan_box, zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Tabel Monitoring Kehadiran & Koreksi Manual",
            "Di bawahnya seluruh catatan jam masuk, jam pulang, status terlambat, izin, maupun koreksi manual pengawas tampil rapi siap diekspor ke laporan absensi.",
            "Zoom tabel kehadiran real-time per karyawan lengkap dengan status jadwal shift.",
            target=att_v.tree, zoom=1.40, highlight=True, settle=0.45,
        )

        # 8. Rekalkulasi Saldo Persediaan
        win._run_inventory_recalculation()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        rec_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Rekalkulasi & Sinkronisasi Saldo Persediaan",
            "Gunakan utilitas Rekalkulasi Persediaan kapan saja dibutuhkan untuk menyinkronkan saldo aktual rak berdasarkan seluruh riwayat kartu stok.",
            "Hitung ulang saldo stok konsisten dari buku besar pergerakan barang.",
            target=rec_dlg, zoom=1.42, highlight=True, settle=0.4,
        )
        _close_extra_windows(win)
        ctx.beat(
            "Ringkasan Menu Operasional",
            "Seluruh operasional harian toko mulai dari KKSO, label harga, barcode, hingga manajemen kehadiran dan identitas staf kini terhubung dalam satu menu.",
            "Siklus Operasional Gudang, Label Toko, dan HRIS karyawan selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )
        _close_extra_windows(win)

    def ch_04_pembelian(ctx):
        _close_extra_windows(win)

        win.switch_to_tab("procurement")
        ctx.pump(0.8)
        ctx.beat(
            "Siklus Pengadaan & Supply Chain Terpadu (Overview)",
            "Menu Pembelian mengelola pengadaan barang secara berurutan dari Permintaan Pembelian PR, Purchase Order PO ke pemasok, Penerimaan Barang BPB, hingga Retur Pembelian.",
            "Pusat Supply Chain: kelola siklus PR → PO → BPB Penerimaan Barang → Retur Supplier.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )

        # 1. Purchase Request (PR)
        win.switch_to_tab("procurement_pr")
        pr_v = win.views.get("procurement_pr")
        _pump_until(ctx, lambda: bool(pr_v.tree_pr.get_children()), 4.0)
        _select_row(pr_v.tree_pr, 0)
        ctx.beat(
            "Daftar Permintaan Pembelian (Purchase Request)",
            "Pada tab PR, tim toko mencatat kebutuhan belanja barang. Baris berwarna menandai status menunggu persetujuan maupun PR yang sudah disetujui Kepala Toko.",
            "Zoom tabel PR: pantau nomor pengajuan, pemasok tujuan, nilai estimasi, & status approval.",
            target=pr_v.tree_pr, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(pr_v, "open_add_pr_dialog"):
            pr_v.open_add_pr_dialog()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            pr_dlg = _find_first_toplevel(win)
            if pr_dlg is not None:
                ctx.beat(
                    "Buat Pengajuan PR Baru Berbasis Stok Minimum",
                    "Saat membuat PR baru, sistem dapat menyarankan jumlah pesanan dari stok di bawah batas minimum toko. Pilih produk, tentukan kuantitas minta, lalu ajukan.",
                    "Form pengajuan PR baru dilengkapi rekomendasi restok otomatis per supplier.",
                    target=getattr(pr_dlg, "card_container", pr_dlg), zoom=1.36, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 2. Purchase Order (PO)
        win.switch_to_tab("procurement_po")
        po_v = win.views.get("procurement_po")
        _pump_until(ctx, lambda: bool(po_v.tree_po.get_children()), 4.0)
        if hasattr(po_v, "open_add_po_dialog"):
            po_v.open_add_po_dialog()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            po_dlg = _find_first_toplevel(win)
            if po_dlg is not None:
                ctx.beat(
                    "Terbitkan Purchase Order (PO) Resmi & Termin Tempo",
                    "Pada form PO, tarik daftar item dari PR yang telah disetujui, pilih syarat pembayaran Tunai atau Tempo lengkap dengan tanggal jatuh tempo, lalu simpan dan cetak surat PO.",
                    "Form penerbitan PO dari PR disetujui beserta harga beli kesepakatan & termin bayar.",
                    target=getattr(po_dlg, "card_container", po_dlg), zoom=1.36, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)
        _select_row(po_v.tree_po, 0)
        ctx.beat(
            "Pantau Status Order & Cetak Ulang Surat PO",
            "Pada tabel PO resmi Anda dapat memantau apakah pesanan masih Open, diterima sebagian, atau selesai lengkap, serta mencetak ulang dokumen PO untuk dikirim ke supplier.",
            "Zoom tabel PO: pantau status pengiriman supplier dan cetak ulang dokumen order.",
            target=po_v.tree_po, zoom=1.45, highlight=True, settle=0.45,
        )

        # 3. Penerimaan Barang (BPB / LPB)
        win.switch_to_tab("procurement_gr")
        gr_v = win.views.get("procurement_gr")
        _pump_until(ctx, lambda: bool(gr_v.tree_po_status.get_children() or gr_v.tree_gr.get_children()), 4.0)
        if hasattr(gr_v, "btn_tab_gr") and gr_v.btn_tab_gr is not None:
            gr_v.btn_tab_gr.invoke()
            ctx.pump(0.45)
        if gr_v.tree_gr.get_children():
            _select_row(gr_v.tree_gr, 0)
            ctx.beat(
                "Daftar Penerimaan Barang (BPB / LPB)",
                "Ketika barang datang, catat dokumen BPB dengan mencocokkan Surat Jalan, jumlah fisik diterima, nomor batch, dan tanggal kedaluwarsa. Stok, HPP rata-rata, dan utang AP terupdate otomatis.",
                "Zoom daftar BPB: setiap penerimaan barang langsung memperbarui stok, HPP & Utang AP.",
                target=gr_v.tree_gr, zoom=1.42, highlight=True, settle=0.45,
            )
            if hasattr(gr_v, "open_add_gr_dialog"):
                gr_v.open_add_gr_dialog()
                _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
                gr_dlg = _find_first_toplevel(win)
                if gr_dlg is not None:
                    ctx.beat(
                        "Form Input Penerimaan Barang, Batch & Kadaluarsa",
                        "Di form input BPB, pilih nomor PO asal, masukkan nomor Surat Jalan supplier serta tanggal expired tiap barang, lalu simpan untuk memasukkan stok ke gudang.",
                        "Isi Surat Jalan, kuantitas fisik terima, nomor batch & tanggal kadaluarsa produk.",
                        target=getattr(gr_dlg, "card_container", gr_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
                    )
        _close_extra_windows(win)

        # 4. Retur Pembelian ke Supplier
        win.switch_to_tab("procurement_return")
        retp_v = win.views.get("procurement_return")
        _pump_until(ctx, lambda: bool(retp_v.tree_ret.get_children()), 4.0)
        _select_row(retp_v.tree_ret, 0)
        ctx.beat(
            "Retur Pembelian Barang Rusak / Kadaluarsa ke Pemasok",
            "Jika ada barang rusak saat bongkar muat atau mendekati kedaluwarsa, catat Retur Pembelian dari referensi BPB agar stok gudang berkurang dan saldo utang ke pemasok ikut terpotong otomatis.",
            "Zoom histori Retur Pembelian: memotong stok gudang sekaligus mengurangi tagihan Utang AP.",
            target=retp_v.tree_ret, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Siklus Pengadaan Barang Selesai",
            "Dengan alur PR, PO, BPB, dan Retur yang saling tertaut, seluruh histori harga modal hingga kewajiban pembayaran supplier selalu akurat tanpa input ganda.",
            "Alur pengadaan PR → PO → BPB → Retur terintegrasi ke inventori dan akuntansi AP.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )
        _close_extra_windows(win)

    def ch_05_master_data(ctx):
        import tkinter as tk
        from tkinter import ttk

        _close_extra_windows(win)

        # 1. Master Produk
        win.switch_to_tab("master_products")
        mp_v = win.views.get("master_products")
        _pump_until(ctx, lambda: bool(mp_v.tree.get_children()), 4.0)
        ctx.beat(
            "Menu Master Data — Katalog Produk (Overview)",
            "Menu Master Data menyimpan seluruh referensi inti toko. Dimulai dari Master Produk untuk mengelola barcode, SKU, HPP modal, harga jual eceran, harga grosir, dan fitur ekspor impor massal.",
            "Katalog Produk TOKOKU: cari SKU/barcode, filter kategori/rak, hingga impor massal Excel.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        _select_row(mp_v.tree, 0)
        ctx.beat(
            "Daftar SKU, Stok & Indikator Margin Produk",
            "Pilih barang pada tabel untuk membuka detail atau menyunting harga. Anda juga dapat mengurutkan kolom maupun menyaring produk berdasarkan kategori, satuan, rak, dan pemasok.",
            "Zoom tabel produk: SKU, barcode, harga beli modal, harga jual, dan stok total toko.",
            target=mp_v.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(mp_v, "open_edit_product_dialog"):
            mp_v.open_edit_product_dialog()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            mp_dlg = _find_first_toplevel(win)
            if mp_dlg is not None:
                ctx.beat(
                    "Form Produk, Kalkulator Margin & Harga Grosir",
                    "Di dialog Edit Produk, atur harga modal beli, persentase target margin otomatis, status kena PPN, serta batas stok minimum gudang dan rak display.",
                    "Atur HPP, target margin jual otomatis, aturan PPN, dan harga bertingkat grosir.",
                    target=getattr(mp_dlg, "card_container", mp_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 2. Kategori, Satuan & Rak Planogram
        for tab, tree_attr, ttl, nar, cap in [
            (
                "master_categories", "tree",
                "Master Kategori Produk",
                "Kelompokkan barang berdasarkan kategori seperti Makanan, Minuman, Sembako, dan Perawatan agar filter katalog maupun laporan penjualan per kategori lebih terstruktur.",
                "Zoom daftar kategori barang beserta tombol Tambah, Edit, dan Hapus teraudit.",
            ),
            (
                "master_units", "tree",
                "Master Satuan Kemasan & Berat",
                "Daftarkan satuan unit barang standar seperti Pcs, Bungkus, Botol, Pack, Kilogram, hingga Dus agar seragam dari penerimaan gudang sampai transaksi kasir.",
                "Standarisasi kode, simbol, dan jenis satuan pecahan untuk barang timbangan.",
            ),
        ]:
            win.switch_to_tab(tab)
            v_cur = win.views.get(tab)
            _pump_until(ctx, lambda v=v_cur, a=tree_attr: bool(getattr(v, a).get_children()), 4.0)
            _select_row(getattr(v_cur, tree_attr), 0)
            ctx.beat(ttl, nar, cap, target=getattr(v_cur, tree_attr), zoom=1.45, highlight=True, settle=0.45)

        win.switch_to_tab("master_racks")
        rk_v = win.views.get("master_racks")
        _pump_until(ctx, lambda: bool(rk_v.tree.get_children()), 4.0)
        _select_row(rk_v.tree, 0)
        ctx.beat(
            "Master Rak Display, Gudang & Lembar Planogram",
            "Pilih salah satu rak pada Master Rak lalu klik Lihat Daftar Item atau Cetak Planogram untuk mengatur produk apa saja yang terpajang di rak display maupun tersimpan di rak gudang.",
            "Zoom daftar rak display & gudang lengkap dengan tombol planogram penataan SKU.",
            target=[rk_v.tree, getattr(rk_v, "btn_view_prods", rk_v.tree)], zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(rk_v, "open_view_products_dialog"):
            rk_v.open_view_products_dialog()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            rk_dlg = _find_first_toplevel(win)
            if rk_dlg is not None:
                ctx.beat(
                    "Isi Produk pada Rak Terpilih",
                    "Jendela ini menampilkan daftar lengkap barang beserta stok di rak tersebut sehingga pramuniaga mudah melakukan pengisian ulang rak display.",
                    "Daftar item dan jumlah stok fisik per lokasi rak terpilih.",
                    target=getattr(rk_dlg, "card_container", rk_dlg), zoom=1.38, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 3. Master Promosi + Form Live Demo Scan Target/Hadiah Terpisah & Live Simulator Margin
        win.switch_to_tab("master_promos")
        pv = win.views.get("master_promos")
        _pump_until(ctx, lambda: bool(pv.tree.get_children()), 4.0)
        ctx.beat(
            "Master Data Promosi & Filter Tipe Seragam",
            "Di halaman Master Promosi, filter pencarian dan dropdown tipe sudah seragam mendukung Potongan Langsung maupun Beli X Gratis Y, lengkap dengan status aktif atau terjadwal.",
            "Zoom bilah filter promosi (Cari kode/nama, Tipe Promo seragam, & Status aktif).",
            target=[pv.ent_search, pv.cb_filter_type, pv.cb_filter_status], zoom=1.70, highlight=True, settle=0.45,
        )
        pv.open_add_promo_dialog()
        _pump_until(ctx, lambda: (_find_first_toplevel(win) is not None and bool(getattr(pv, "products", None))), 4.0)
        p_dlg = _find_first_toplevel(win)
        if p_dlg is not None:
            cards_lf = [w for w in _walk_widgets(p_dlg.card_container) if isinstance(w, tk.LabelFrame)]
            sim_btn = _find_widget_by_text(p_dlg.bottom_bar, "Simulasi")
            if cards_lf:
                c1 = cards_lf[0]
                c1_entries = [w for w in _walk_widgets(c1) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                c1_combos = [w for w in _walk_widgets(c1) if isinstance(w, ttk.Combobox)]
                # c1_entries: [ent_code, ent_name, ent_search_prod, ent_search_rew]
                if len(c1_entries) >= 2:
                    c1_entries[1].delete(0, "end")
                    c1_entries[1].insert(0, "Beli 1 Bimoli Gratis 1 Indomie")
                if c1_combos:
                    vals = list(c1_combos[0].cget("values"))
                    if len(vals) >= 2:
                        c1_combos[0].set(vals[1])
                        c1_combos[0].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.2)
                if len(c1_entries) >= 3:
                    c1_entries[2].focus_set()
                    c1_entries[2].delete(0, "end")
                    c1_entries[2].insert(0, "8992741910015")
                    c1_entries[2].event_generate("<Return>")
                    ctx.pump(0.45)
                if len(c1_combos) >= 2 and str(c1_combos[1].get()).startswith("--"):
                    match_t = next((v for v in c1_combos[1].cget("values") if "8992741910015" in str(v)), None)
                    if match_t:
                        c1_combos[1].set(match_t)
                        c1_combos[1].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.25)
                if len(c1_entries) >= 4:
                    c1_entries[3].focus_set()
                    c1_entries[3].delete(0, "end")
                    c1_entries[3].insert(0, "8998866200213")
                    c1_entries[3].event_generate("<Return>")
                    ctx.pump(0.45)
                if len(c1_combos) >= 3 and str(c1_combos[2].get()).startswith("--"):
                    match_r = next((v for v in c1_combos[2].cget("values") if "8998866200213" in str(v)), None)
                    if match_r:
                        c1_combos[2].set(match_r)
                        c1_combos[2].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.25)
                ctx.beat(
                    "Isi Promo Beli X Gratis Y (Target & Hadiah Terpisah)",
                    "Saat membuat promo Beli X Gratis Y, pilih atau scan item target pada baris pertama dan item hadiah pada baris kedua secara independen sehingga kedua deskripsi tidak pernah tertukar.",
                    "Zoom Bagian 1: ketik/scan item target (Bimoli 2L) dan item hadiah (Indomie) terpisah.",
                    target=c1, zoom=1.48, click=True, highlight=True, settle=0.45,
                )
            if sim_btn is not None:
                try:
                    sim_btn.invoke()
                    ctx.pump(0.35)
                except Exception:
                    pass
            if len(cards_lf) >= 4:
                sim_target = [cards_lf[3], sim_btn] if sim_btn is not None else cards_lf[3]
                ctx.beat(
                    "Jalankan Live Simulator Margin & Proteksi Floor Price",
                    "Klik Jalankan Simulasi Margin sebelum menyimpan. Panel simulator menampilkan HPP modal gabungan, potongan promo, harga konsumen, dan sisa margin agar toko dipastikan tidak merugi.",
                    "Zoom Live Simulator: pastikan status hijau (AMAN) di atas HPP modal sebelum disimpan.",
                    target=sim_target, zoom=1.48, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 4. Pelanggan & Supplier
        win.switch_to_tab("master_customers")
        cus_v = win.views.get("master_customers")
        _pump_until(ctx, lambda: bool(cus_v.tree.get_children()), 4.0)
        _select_row(cus_v.tree, 0)
        ctx.beat(
            "Master Data Pelanggan, Tier Member & Poin",
            "Kelola data pelanggan keanggotaan Regular, Silver, Gold, hingga Platinum beserta perolehan poin belanja yang bisa disaring per tingkat keanggotaan.",
            "Zoom tabel Pelanggan: kode member, kontak, tier keanggotaan, & saldo poin loyalitas.",
            target=cus_v.tree, zoom=1.45, highlight=True, settle=0.45,
        )

        win.switch_to_tab("master_suppliers")
        sup_v = win.views.get("master_suppliers")
        _pump_until(ctx, lambda: bool(sup_v.tree.get_children()), 4.0)
        _select_row(sup_v.tree, 0)
        ctx.beat(
            "Master Data Supplier, Status PKP & Termin Tempo",
            "Simpan data lengkap pemasok meliputi nomor NPWP atau status PKP pajak, nomor rekening transfer pelunasan, dan batas jangka waktu tempo pembayaran faktur.",
            "Zoom tabel Supplier: status PKP PPN, kontak pemasok, rekening, dan termin jatuh tempo.",
            target=sup_v.tree, zoom=1.45, highlight=True, settle=0.45,
        )

        ctx.beat(
            "Ringkasan Menu Master Data",
            "Semua data referensi mulai produk, satuan, rak, promosi, member, hingga supplier terpusat rapi dan siap digunakan oleh modul transaksi maupun pembukuan.",
            "Master Data lengkap tersinkron ke POS, Inventori, Pembelian, & Akuntansi.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )
        _close_extra_windows(win)

    def ch_06_keuangan(ctx):
        _close_extra_windows(win)

        # 1. Utang Usaha Supplier (AP)
        win.switch_to_tab("accounting_ap")
        ap_v = win.views.get("accounting_ap")
        _pump_until(ctx, lambda: bool(ap_v.tree.get_children()), 4.0)
        ctx.beat(
            "Menu Keuangan — Utang Usaha Supplier (Overview)",
            "Menu Keuangan memusatkan seluruh pembukuan akuntansi ritel: Utang Usaha supplier, Piutang konsumen, Rekap PPN, Bagan Akun, Buku Besar Double-Entry, Aktiva Tetap, dan Saldo Awal.",
            "Utang Usaha Supplier (AP): pantau faktur tempo, jatuh tempo, dan histori cicilan.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        _select_row(ap_v.tree, 0)
        ctx.beat(
            "Pantau Faktur Jatuh Tempo & Catat Pembayaran AP",
            "Pilih faktur utang pemasok pada tabel lalu klik Bayar Cicilan atau Pelunasan. Pembayaran yang dicatat otomatis memotong sisa utang sekaligus menghasilkan jurnal pengeluaran kas atau bank.",
            "Zoom tabel tagihan Utang Supplier (AP) dan tombol aksi bayar cicilan / rincian faktur.",
            target=[ap_v.tree, getattr(ap_v, "btn_pay", ap_v.tree)], zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(ap_v, "_open_selected_pay_modal") and ap_v.tree.get_children():
            ap_v._open_selected_pay_modal()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            ap_dlg = _find_first_toplevel(win)
            if ap_dlg is not None:
                if hasattr(ap_dlg, "_set_full_amount"):
                    try:
                        ap_dlg._set_full_amount()
                        ctx.pump(0.25)
                    except Exception:
                        pass
                ctx.beat(
                    "Dialog Pembayaran Cicilan / Pelunasan Utang AP",
                    "Isi nominal bayar, pilih metode Tunai atau Transfer Bank, masukkan nomor referensi bukti bayar, lalu konfirmasi pelunasan tanpa mengubah jurnal secara manual.",
                    "Input nominal cicilan AP, metode bayar bank/tunai, & nomor referensi transfer.",
                    target=getattr(ap_dlg, "card_container", ap_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 2. Piutang Dagang Konsumen (AR)
        win.switch_to_tab("accounting_ar")
        ar_v = win.views.get("accounting_ar")
        _pump_until(ctx, lambda: bool(ar_v.tree.get_children()), 4.0)
        _select_row(ar_v.tree, 0)
        ctx.beat(
            "Kelola Piutang Dagang Pelanggan (AR)",
            "Pada modul Piutang Dagang AR, pantau tagihan penjualan tempo pelanggan member beserta sisa angsuran dan tanggal jatuh temponya.",
            "Zoom tabel Piutang Pelanggan (AR) lengkap dengan nilai sisa tagihan & status bayar.",
            target=ar_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(ar_v, "_open_selected_pay_modal") and ar_v.tree.get_children():
            ar_v._open_selected_pay_modal()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            ar_dlg = _find_first_toplevel(win)
            if ar_dlg is not None:
                ctx.beat(
                    "Terima Angsuran / Pelunasan Piutang Member",
                    "Klik Bayar untuk mencatat penerimaan angsuran piutang pelanggan. Saldo piutang member langsung berkurang dan jurnal penerimaan kas masuk terbentuk seimbang.",
                    "Dialog terima cicilan piutang (AR): isi jumlah dibayar lalu simpan penerimaan.",
                    target=getattr(ar_dlg, "card_container", ar_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 3. Rekapitulasi PPN & e-Faktur Pajak
        win.switch_to_tab("report_tax_recap")
        tax_v = win.views.get("report_tax_recap")
        _pump_until(ctx, lambda: bool(getattr(tax_v, "tax_summary", None) is not None), 4.0)
        ctx.beat(
            "Rekapitulasi PPN Keluaran, Masukan & Kurang Bayar",
            "Layar Pajak PPN menghitung selisih PPN Keluaran penjualan dengan PPN Masukan pembelian beserta koreksi retur masa pajak berjalan.",
            "Zoom banner ringkasan PPN Keluaran, PPN Masukan, Retur Pajak, & status kurang/lebih bayar.",
            target=getattr(tax_v, "kpi_banner", tax_v), zoom=1.48, highlight=True, settle=0.45,
        )
        if hasattr(tax_v, "notebook") and getattr(tax_v, "tab_keluaran", None) is not None:
            tax_v.notebook.select(tax_v.tab_keluaran)
            ctx.pump(0.45)
            ctx.beat(
                "Rincian Transaksi PPN & Ekspor Faktur Pajak",
                "Berpindah tab ke Pajak Keluaran atau Masukan untuk mengaudit nilai DPP dan PPN per nomor nota serta mengekspor CSV e-Faktur maupun laporan Excel pajak.",
                "Zoom tabel transaksi PPN Keluaran siap audit DPP/PPN dan ekspor CSV e-Faktur.",
                target=getattr(tax_v, "tree_keluaran", tax_v), zoom=1.42, click=True, highlight=True, settle=0.45,
            )

        # 4. Bagan Akun (CoA)
        win.switch_to_tab("accounting_coa")
        coa_v = win.views.get("accounting_coa")
        _pump_until(ctx, lambda: bool(coa_v.tree.get_children()), 4.0)
        _select_row(coa_v.tree, 0)
        ctx.beat(
            "Bagan Akun Akuntansi (Chart of Accounts)",
            "Bagan Akun menyediakan kode akun standar ritel untuk kelompok Aset, Liabilitas, Ekuitas, Pendapatan, HPP, dan Beban lengkap dengan ringkasan posisi akun di bagian atas.",
            "Zoom struktur CoA standar ritel untuk pencatatan jurnal akuntansi berpasangan.",
            target=coa_v.tree, zoom=1.45, highlight=True, settle=0.45,
        )

        # 5. Buku Besar & Jurnal Umum (Double-Entry)
        win.switch_to_tab("accounting_journal")
        jrn_v = win.views.get("accounting_journal")
        _pump_until(ctx, lambda: bool(jrn_v.tree_master.get_children()), 4.0)
        _select_row(jrn_v.tree_master, 0)
        if hasattr(jrn_v, "_on_master_selected"):
            try:
                jrn_v._on_master_selected()
                ctx.pump(0.45)
            except Exception:
                pass
        ctx.beat(
            "Audit Buku Besar & Baris Debit Kredit Jurnal Umum",
            "Pilih nomor jurnal pada tabel atas untuk melihat rincian pasangan akun Debit dan Kredit seimbang di tabel bawah yang dihasilkan otomatis oleh penjualan, pembelian, maupun retur.",
            "Zoom detail jurnal berpasangan: pastikan total Debit dan Kredit selalu seimbang.",
            target=getattr(jrn_v, "tree_detail", jrn_v.tree_master), zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(jrn_v, "_on_add_manual"):
            jrn_v._on_add_manual()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            j_dlg = _find_first_toplevel(win)
            if j_dlg is not None:
                ctx.beat(
                    "Input Jurnal Penyesuaian Manual",
                    "Untuk penyesuaian akuntansi khusus seperti biaya sewa atau koreksi akun, buka Tambah Jurnal Manual lalu masukkan akun Debit dan Kredit dengan total seimbang.",
                    "Form Jurnal Manual dengan penghitung keseimbangan Debit dan Kredit otomatis.",
                    target=getattr(j_dlg, "card_container", j_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 6. Daftar Aktiva Tetap & Penyusutan
        win.switch_to_tab("accounting_fixed_asset")
        fa_v = win.views.get("accounting_fixed_asset")
        _pump_until(ctx, lambda: bool(fa_v.tree.get_children()), 4.0)
        _select_row(fa_v.tree, 0)
        ctx.beat(
            "Daftar Aktiva Tetap, Nilai Buku & Label Aset",
            "Catat perlengkapan serta inventaris bernilai seperti Rak Gondola atau PC Kasir untuk memantau harga perolehan, akumulasi penyusutan, nilai buku bersih, serta cetak stiker label aset.",
            "Zoom daftar Aktiva Tetap toko: nilai perolehan, umur ekonomis, dan nilai buku bersih.",
            target=fa_v.tree, zoom=1.42, highlight=True, settle=0.45,
        )
        if hasattr(fa_v, "_on_open_depreciation_modal"):
            fa_v._on_open_depreciation_modal()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
            dep_dlg = _find_first_toplevel(win)
            if dep_dlg is not None:
                ctx.beat(
                    "Posting Penyusutan Aktiva Tetap Bulanan",
                    "Pilih bulan dan tahun periode lalu jalankan Posting Penyusutan agar beban penyusutan bulanan tercatat otomatis ke jurnal Buku Besar.",
                    "Dialog Posting Penyusutan bulanan otomatis menghasilkan jurnal Beban Penyusutan.",
                    target=getattr(dep_dlg, "card_container", dep_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        _close_extra_windows(win)

        # 7. Saldo Awal & Modal Usaha
        win.switch_to_tab("accounting_opening_balance")
        ob_v = _find_first_toplevel(win) or win.views.get("accounting_opening_balance")
        ctx.pump(0.6)
        ob_summary = getattr(ob_v, "summary_box", None) or getattr(ob_v, "card_container", ob_v)
        ctx.beat(
            "Input Saldo Awal Neraca & Modal Usaha",
            "Gunakan Saldo Awal saat pertama kali memakai sistem untuk menginput saldo Kas, Bank, Persediaan, Utang maupun Modal Pemilik dengan indikator keseimbangan Debit dan Kredit.",
            "Input saldo pembuka per akun dengan indikator balance Debit = Kredit otomatis.",
            target=ob_summary, zoom=1.42, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)
        ctx.beat(
            "Siklus Akuntansi Menu Keuangan Selesai",
            "Seluruh buku pembantu Utang Piutang, Pajak PPN, Aktiva Tetap, dan Buku Besar terjaga otomatis dari transaksi operasional harian.",
            "Pembukuan Double-Entry lengkap siap dipakai menyusun Laporan Keuangan.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def ch_07_tutup_periode(ctx):
        _close_extra_windows(win)

        # 1. End of Day (EOD / Z-Report)
        win.switch_to_tab("eod")
        eod_v = win.views.get("eod")
        ctx.pump(0.75)
        ctx.beat(
            "Menu Tutup Periode — End of Day / Z-Report (Overview)",
            "Di penghujung hari operasional toko, buka menu Tutup Periode lalu jalankan End of Day EOD untuk mengunci transaksi harian, merangkum Z-Report, dan memposting jurnal tutup hari.",
            "Halaman Tutup Hari (EOD): periksa tanggal belum closing, shift terbuka, & eksekusi Z-Report.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        eod_target = [getattr(eod_v, "tree_pending", eod_v), getattr(eod_v, "btn_eod_exec", eod_v)]
        ctx.beat(
            "Periksa Pending Shift & Proses Closing Harian",
            "Tabel atas menunjukkan hari operasional yang belum ditutup beserta jumlah shift masih terbuka. Pastikan semua shift kasir sudah tutup sebelum menekan tombol Tutup Hari EOD.",
            "Zoom tabel status pending EOD & tombol eksekusi penutupan hari (Z-Report).",
            target=eod_target, zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        if hasattr(eod_v, "_switch_tab"):
            eod_v._switch_tab("hist")
            ctx.pump(0.6)
            if eod_v.tree.get_children():
                _select_row(eod_v.tree, 0)
                if hasattr(eod_v, "_view_selected_z_report"):
                    eod_v._view_selected_z_report()
                    _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
                    z_dlg = _find_first_toplevel(win)
                    if z_dlg is not None:
                        ctx.beat(
                            "Pratinjau Dokumen Z-Report Harian",
                            "Riwayat Z-Report menampilkan ringkasan omset harian per metode bayar, mutasi kas, selisih kasir, dan status tutup hari yang bisa dicetak ke printer thermal.",
                            "Pratinjau Z-Report resmi harian siap cetak dan audit.",
                            target=z_dlg, zoom=1.36, highlight=True, settle=0.45,
                        )
        _close_extra_windows(win)

        # 2. Month End Closing (EOM)
        win.switch_to_tab("eom")
        eom_v = win.views.get("eom")
        ctx.pump(0.65)
        eom_ctrl = [getattr(eom_v, "ent_eom_month", eom_v), getattr(eom_v, "btn_eom_preview", eom_v), getattr(eom_v, "btn_eom_exec", eom_v)]
        ctx.beat(
            "Tutup Bulan / Month End Closing (EOM)",
            "Pada akhir bulan, masuk ke menu Tutup Bulan EOM, pilih bulan dan tahun, klik Pratinjau untuk memastikan saldo bulanan konsisten, lalu jalankan Tutup Bulan untuk mengunci buku akuntansi.",
            "Zoom kontrol Tutup Bulan (EOM): pilih periode, pratinjau saldo bulanan, & kunci buku.",
            target=eom_ctrl, zoom=1.55, click=True, highlight=True, settle=0.45,
        )

        # 3. Arsip Periode
        win.switch_to_tab("closing_archive")
        arch_v = win.views.get("closing_archive")
        _pump_until(ctx, lambda: bool(arch_v.tree.get_children()), 4.0)
        _select_row(arch_v.tree, 0)
        ctx.beat(
            "Arsip Riwayat Penutupan Periode Harian & Bulanan",
            "Seluruh dokumen hasil closing EOD, shift, maupun EOM tersimpan terpusat di Arsip Riwayat Penutupan sehingga mudah dicari dan dilihat kembali kapan saja.",
            "Zoom arsip dokumen closing harian & bulanan siap tinjau ulang.",
            target=arch_v.tree, zoom=1.42, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Ringkasan Menu Tutup Periode",
            "Rutinitas EOD setiap tutup toko dan EOM setiap akhir bulan menjaga pembukuan toko tetap terkunci aman dari perubahan mundur.",
            "Tutup Periode EOD, EOM, & Arsip menjaga integritas buku kas dan jurnal.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )
        _close_extra_windows(win)

    def ch_08_laporan(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)

        # 1. Laporan Penjualan (Summary vs Detail Item)
        _close_extra_windows(win)
        win._open_report_sales_summary()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
        top_s = _find_first_toplevel(win)
        sv = _find_view_in_top(top_s, "report_mode")
        _pump_until(ctx, lambda: bool(getattr(getattr(sv, "tree", None), "get_children", lambda: [])()), 4.0)
        ctx.beat(
            "Menu Laporan-Laporan — Laporan Penjualan (Overview)",
            "Seluruh laporan dibuka dalam jendela layar penuh lengkap dengan filter tanggal, pencarian, serta ekspor Excel atau CSV. Kita mulai dari Laporan Penjualan kasir.",
            "Laporan Penjualan: filter tanggal/shift/kasir, kartu KPI omset, dan ekspor Excel.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        if hasattr(sv, "kpi_frame"):
            ctx.beat(
                "Kartu KPI Omset, Margin Laba & Kecepatan Transaksi",
                "Bagian atas menyajikan total omset penjualan, nilai laba margin, jumlah nota transaksi, serta rincian dasar pengenaan pajak dan PPN secara otomatis.",
                "Zoom panel KPI Penjualan: omset kotor, margin laba, jumlah nota & pelanggan.",
                target=sv.kpi_frame, zoom=1.48, highlight=True, settle=0.45,
            )
        if hasattr(sv, "set_report_mode"):
            sv.set_report_mode("items")
            _pump_until(ctx, lambda: bool(sv.tree.get_children()), 4.0)
            ctx.beat(
                "Ganti Mode Rekap Per Barang (SKU Terjual)",
                "Klik tombol mode tampilan untuk beralih antara Ringkasan Nota, Detail Transaksi, hingga Rekapitulasi Per Item SKU guna menganalisis barang paling banyak terjual.",
                "Zoom tabel Mode Per Item SKU: bandingkan qty terjual, omset, & margin per produk.",
                target=sv.tree, zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        _close_extra_windows(win)

        # 2. Laporan Retur Penjualan & Pembelian BPB
        for opener, ttl, nar, cap in [
            (
                win._open_report_sales_return,
                "Laporan Retur Penjualan Konsumen",
                "Laporan Retur Penjualan merangkum seluruh pengembalian barang dari pembeli lengkap dengan nota asal, alasan retur, cara pengembalian dana, dan total nilai refund.",
                "Zoom tabel Laporan Retur Penjualan konsumen & filter rentang tanggal.",
            ),
            (
                win._open_report_purchase_bpb,
                "Laporan Pembelian & Penerimaan Barang (BPB)",
                "Laporan Pembelian menampilkan rincian seluruh faktur BPB dari berbagai pemasok beserta total DPP, PPN masukan, dan nilai tagihan masuk.",
                "Zoom rekap pembelian BPB per pemasok lengkap dengan nilai DPP dan PPN masukan.",
            ),
        ]:
            opener()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            tp = _find_first_toplevel(win)
            vw = _find_view_in_top(tp, "tree")
            _pump_until(ctx, lambda: bool(getattr(getattr(vw, "tree", None), "get_children", lambda: [])()), 3.5)
            ctx.beat(ttl, nar, cap, target=getattr(vw, "tree", tp), zoom=1.40, highlight=True, settle=0.45)
            _close_extra_windows(win)

        # 3. Laporan Saldo, Kartu Stok & Mutasi LPPTK
        win._open_stock_overview_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
        tp_st = _find_first_toplevel(win)
        sv_st = _find_view_in_top(tp_st, "notebook")
        _pump_until(ctx, lambda: bool(getattr(getattr(sv_st, "tree", None), "get_children", lambda: [])()), 4.0)
        ctx.beat(
            "Laporan Posisi Saldo & Nilai Aset Persediaan",
            "Pada tab Posisi Saldo Stok, lihat jumlah stok gudang, stok rak display, nilai aset modal tertanam, serta peringatan produk dengan stok menipis atau habis.",
            "Zoom tabel Saldo Stok: pantau kuantitas gudang, display, & total nilai aset barang.",
            target=getattr(sv_st, "tree", tp_st), zoom=1.42, highlight=True, settle=0.45,
        )
        if hasattr(sv_st, "switch_to_stock_card"):
            sv_st.switch_to_stock_card()
            ctx.pump(0.6)
            ctx.beat(
                "Tab Kartu Stok Historis per SKU Barang",
                "Berpindah ke tab Kartu Stok untuk melacak histori masuk keluar per lembar mutasi suatu produk, lengkap dengan saldo awal, stok masuk, stok keluar, dan saldo akhir.",
                "Tab Kartu Stok: audit kronologis setiap perubahan stok per barang.",
                target=getattr(sv_st, "tab_card", tp_st), zoom=1.35, click=True, highlight=True, settle=0.45,
            )
        if hasattr(sv_st, "switch_to_movement_summary"):
            sv_st.switch_to_movement_summary()
            ctx.pump(0.6)
            ctx.beat(
                "Tab Rekapitulasi Mutasi Stok (LPPTK)",
                "Tab Rekap Mutasi LPPTK menyajikan ringkasan saldo awal, total masuk, keluar, dan saldo akhir seluruh produk dalam nilai kuantitas maupun rupiah untuk kontrol gudang.",
                "Tab Mutasi LPPTK: ringkasan keluar-masuk barang seluruh katalog per periode.",
                target=getattr(sv_st, "tab_movement", tp_st), zoom=1.35, click=True, highlight=True, settle=0.45,
            )
        _close_extra_windows(win)

        # 4. Laporan Keuangan (Neraca -> Laba Rugi -> Neraca Saldo)
        win._open_report_financial()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
        tp_f = _find_first_toplevel(win)
        fv = _find_view_in_top(tp_f, "notebook")
        _pump_until(ctx, lambda: bool(getattr(fv, "report_data", None)), 4.5)
        if hasattr(fv, "notebook") and getattr(fv, "tab_bs", None) is not None:
            fv.notebook.select(fv.tab_bs)
            ctx.pump(0.35)
        ctx.beat(
            "Laporan Keuangan Backoffice — Neraca Keuangan",
            "Laporan Keuangan mengambil data langsung dari Buku Besar. Tab Neraca menampilkan posisi Aset, Liabilitas, dan Ekuitas toko secara seimbang.",
            "Tab Neraca: pantau komposisi Kas, Persediaan, Aktiva, Utang, dan Modal Pemilik.",
            target=getattr(fv, "tab_bs", tp_f), zoom=1.32, highlight=True, settle=0.45,
        )
        if hasattr(fv, "notebook") and getattr(fv, "tab_is", None) is not None:
            fv.notebook.select(fv.tab_is)
            ctx.pump(0.35)
            ctx.beat(
                "Laporan Laba Rugi, Arus Kas & Perubahan Ekuitas",
                "Berpindah ke tab Laba Rugi untuk melihat pendapatan penjualan bersih, HPP, laba kotor, biaya operasional, hingga laba bersih periode, beserta tab Ekuitas, Arus Kas, dan Neraca Saldo.",
                "Tab Laba Rugi: rincian pendapatan, HPP rata-rata bergerak, biaya, & laba bersih.",
                target=getattr(fv, "tab_is", tp_f), zoom=1.34, click=True, highlight=True, settle=0.45,
            )
        _close_extra_windows(win)

        # 5. Pareto ABC, Audit Kasir & Rekap Absensi
        for opener, ttl, nar, cap in [
            (
                win._open_report_product_abc,
                "Analisis Pareto ABC & Kontribusi Omset",
                "Laporan Pareto ABC mengelompokkan barang kelas A penyumbang delapan puluh persen omset, kelas B, dan kelas C untuk membantu strategi stok dan promo toko.",
                "Zoom peringkat kontribusi omset produk (Kelas A, B, C) beserta persentase margin.",
            ),
            (
                win._open_report_cashier_audit,
                "Laporan Audit Kinerja & Anomali Kasir",
                "Audit Kasir membantu pemilik memantau total transaksi, selisih kurang atau lebih uang laci, serta frekuensi void atau pembatalan oleh setiap kasir.",
                "Zoom indikator KPI selisih kas laci, void, dan kinerja keamanan tiap kasir.",
            ),
            (
                win._open_report_attendance,
                "Laporan Rekapitulasi Absensi & Kehadiran",
                "Terakhir, Laporan Absensi merangkum jumlah hadir, keterlambatan, izin, sakit, cuti, dan jam lembur seluruh karyawan siap cetak atau ekspor ke Excel penggajian.",
                "Zoom tabel Rekapitulasi Absensi karyawan terfilter periode & status hadir.",
            ),
        ]:
            opener()
            _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
            tp = _find_first_toplevel(win)
            vw = _find_view_in_top(tp, "tree")
            ctx.pump(0.6)
            ctx.beat(ttl, nar, cap, target=getattr(vw, "tree", tp), zoom=1.38, highlight=True, settle=0.45)
            _close_extra_windows(win)

        ctx.beat(
            "Ringkasan Menu Laporan-Laporan",
            "Semua laporan penjualan, stok, akuntansi, audit kasir, hingga absensi tersedia interaktif dengan ekspor Excel dan CSV siap olah.",
            "Seluruh 16+ laporan operasional, keuangan, dan analitik siap cetak & ekspor.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def ch_09_pengaturan(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)

        # 1. Profil Toko & Logo
        win._open_store_profile_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        sp_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Menu Pengaturan — Profil Toko & Logo Cabang",
            "Pada Pengaturan Profil Toko, atur nama usaha, kode cabang, alamat lengkap, nomor telepon, serta unggah logo cabang yang tampil pada header aplikasi, nota struk, dan ID Card karyawan.",
            "Zoom form Profil Toko: identitas cabang dan pratinjau logo usaha terpadu.",
            target=getattr(sp_dlg, "card_container", sp_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        # 2. Tampilan Nota Struk
        win._open_receipt_template_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        rt_dlg = _find_first_toplevel(win)
        rt_prev = getattr(rt_dlg, "txt_preview", None) or getattr(rt_dlg, "card_container", rt_dlg)
        ctx.beat(
            "Pengaturan Template & Pratinjau Nota Struk Thermal",
            "Sesuaikan ukuran kertas lima puluh delapan atau delapan puluh milimeter, centang tampilkan barcode atau logo, ubah catatan kaki garansi, dan periksa langsung pada kotak pratinjau struk.",
            "Zoom panel pratinjau langsung tampilan struk thermal sesuai pengaturan opsi cetak.",
            target=rt_prev, zoom=1.45, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        # 3. Station POS & Hardware
        win._open_station_config_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        st_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Konfigurasi Terminal Station POS & Deteksi Hardware",
            "Aplikasi mendeteksi otomatis Hostname, IP LAN, MAC address, printer thermal terpasang, dan port scanner barcode untuk dikaitkan dengan register terminal seperti POS-01 atau POS-02.",
            "Zoom deteksi perangkat keras & tabel pendaftaran terminal station kasir lokal.",
            target=getattr(st_dlg, "card_container", st_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        # 4. RBAC + Foto Karyawan 6x8 + Matriks Permission Role
        win._open_rbac_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.5)
        rb_dlg = _find_first_toplevel(win)
        _pump_until(ctx, lambda: bool(getattr(getattr(rb_dlg, "tree_users", None), "get_children", lambda: [])()), 3.5)
        if hasattr(rb_dlg, "tree_users"):
            _select_row(rb_dlg.tree_users, 1 if len(rb_dlg.tree_users.get_children()) > 1 else 0)
            ctx.beat(
                "Manajemen Pengguna & Hak Akses (RBAC)",
                "Di jendela Hak Akses RBAC, admin mengelola akun seluruh staf beserta role masing-masing. Pilih satu akun pengguna lalu klik Edit Pengguna untuk mengatur detail dan fotonya.",
                "Zoom daftar pengguna sistem: pilih akun untuk menyunting role, NIK, & foto karyawan.",
                target=rb_dlg.tree_users, zoom=1.40, click=True, highlight=True, settle=0.45,
            )
            if hasattr(rb_dlg, "_open_edit_user_dialog"):
                rb_dlg._open_edit_user_dialog()
                _pump_until(ctx, lambda: (_find_first_toplevel(win) is not None and _find_first_toplevel(win) is not rb_dlg), 3.0)
                u_dlg = _find_first_toplevel(win)
                if u_dlg is not None and u_dlg is not rb_dlg:
                    photo_widgets = [
                        getattr(u_dlg, "lbl_photo_preview", None),
                        getattr(u_dlg, "btn_choose_photo", None),
                        getattr(u_dlg, "btn_remove_photo", None),
                    ]
                    p_target = photo_widgets if all(photo_widgets) else getattr(u_dlg, "card_container", u_dlg)
                    ctx.beat(
                        "Unggah Foto Profil Karyawan 6x8 di Form Pengguna",
                        "Di dalam form Pengguna tersedia kolom Foto Profil rasio enam kali delapan. Foto yang diunggah atau dihapus di sini otomatis tersinkron ke modul Cetak ID Card dan Absensi.",
                        "Zoom area Foto Profil 6x8: unggah/hapus foto staf langsung tersinkron ke ID Card.",
                        target=p_target, zoom=1.72, click=True, highlight=True, settle=0.45,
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
                    "Tab Role & Izin Akses Granular per Modul",
                    "Pada tab Daftar Role, admin dapat menentukan lima puluh dua hak akses granular mulai izin kasir POS, void, persetujuan PR, hingga penutupan periode buku untuk setiap peran staf.",
                    "Zoom tab Daftar Role: atur checklist hak akses terperinci untuk Admin, Supervisor, & Kasir.",
                    target=getattr(rb_dlg, "tree_roles", rb_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                )
            except Exception:
                pass
        _close_extra_windows(win)

        # 5. Bot Telegram & Database Backup/Restore
        win._open_telegram_config_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        tg_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Konfigurasi Notifikasi Real-Time Bot Telegram",
            "Masukkan token Bot Telegram dan daftar Chat ID penerima untuk mengirim peringatan stok kritis, laporan shift, retur kasir, dan EOD otomatis ke ponsel pemilik toko.",
            "Zoom daftar penerima notifikasi Telegram & checklist peristiwa pemicu pesan otomatis.",
            target=getattr(tg_dlg, "card_container", tg_dlg), zoom=1.35, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        win._open_backup_restore_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        bk_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Backup & Restore Database Terenkripsi + Jadwal Otomatis",
            "Modul Backup dan Restore menjaga keamanan data toko dengan cadangan SQLite maupun MySQL disertai checksum SHA-256, pemulihan satu klik, serta jadwal pencadangan harian Windows.",
            "Zoom panel Backup Manual, verifikasi file Restore SHA-256, & jadwal otomatis harian.",
            target=getattr(bk_dlg, "card_container", bk_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        ctx.beat(
            "Ringkasan Menu Pengaturan Sistem",
            "Seluruh pengaturan toko, printer struk, perangkat keras terminal, akun RBAC berfoto, Telegram, hingga backup data tersusun terpusat di Menu Pengaturan.",
            "Konfigurasi perangkat lunak, hak akses staf, & ketahanan data toko lengkap.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def ch_10_about(ctx):
        _close_extra_windows(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)

        win._show_about_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        ab_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Menu About — Informasi Versi & Status Lisensi",
            "Menu About menampilkan versi aplikasi TOKOKU POS terkini, identitas stasiun terminal aktif, status lisensi perangkat, serta tombol cepat menuju alat bantu teknis.",
            "Zoom jendela Tentang TOKOKU: informasi versi, arsitektur, & status lisensi aktif.",
            target=getattr(ab_dlg, "card_container", ab_dlg), zoom=1.38, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        win._show_shortcuts_dialog()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        sc_dlg = _find_first_toplevel(win)
        ctx.beat(
            "Daftar Tombol Pintas Keyboard Kasir (F1–F12)",
            "Buka jendela Tombol Pintas kapan saja untuk menghafal shortcut cepat seperti F1 membuka POS, F2 fokus scanner, F4 Tunai, F8 QRIS, Ctrl B ke Dashboard, dan Ctrl L kunci Siaga.",
            "Zoom panduan shortcut lengkap kasir & navigasi cepat tanpa menyentuh mouse.",
            target=getattr(sc_dlg, "card_container", sc_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        win._show_log_viewer_modal()
        _pump_until(ctx, lambda: _find_first_toplevel(win) is not None, 3.0)
        lg_dlg = _find_first_toplevel(win)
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
            "Pemantau Log Aktivitas & Folder Log Sistem",
            "Gunakan Pemantau Log untuk mencari kata kunci aktivitas atau galat program langsung di layar, dan pilih Buka Folder Log jika tim dukungan membutuhkan berkas catatan teknis.",
            "Zoom kolom pencarian kata kunci log & tampilan baris riwayat sistem real-time.",
            target=getattr(lg_dlg, "card_container", lg_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        _close_extra_windows(win)

        ctx.beat(
            "Seluruh 10 Modul Tutorial TOKOKU POS Selesai",
            "Terima kasih telah mengikuti panduan lengkap aplikasi desktop TOKOKU POS dari menu Aplikasi hingga About. Gunakan file panduan tertulis dan portal pemutar kapan pun dibutuhkan.",
            "Sepuluh video tutorial interaktif per menu & panduan lengkap siap digunakan tim toko.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.6,
        )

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
    parser = argparse.ArgumentParser(description="Rekam Video Tutorial TOKOKU POS (Per Halaman atau Per Menu)")
    parser.add_argument("--mode", choices=["pages", "menus"], default="pages", help="Mode rekaman: pages (per halaman) atau menus (10 menu lama)")
    parser.add_argument("--only", help="Slug chapter dipisah koma, misal: 03_01_stock_opname_kkso", default=None)
    parser.add_argument("--skip-seed", action="store_true", help="Pakai DB tutorial yang sudah ada")
    parser.add_argument("--skip-guides", action="store_true", help="Jangan regenerasi index.html/PANDUAN_LENGKAP dulu (untuk sampel)")
    parser.add_argument("--clean-guides", action="store_true", help="Hapus metadata chapter lama sebelum menulis panduan baru")
    parser.add_argument("--source", choices=["existing", "dummy"], default="existing",
                        help="existing: salinan read-only data DB produksi (.env) + dummy; dummy: data contoh saja")
    parser.add_argument("--out", help="Direktori output", default=str(PROJECT_ROOT / "demo-out"))
    args = parser.parse_args()

    out_dir = Path(args.out).resolve()
    db_path = out_dir / "_work" / "tutorial.db"
    # Ambil URL DB sumber SEBELUM DATABASE_URL dialihkan ke SQLite tutorial
    from dotenv import dotenv_values
    source_db_url = os.environ.get("DATABASE_URL") or dotenv_values(PROJECT_ROOT / ".env").get("DATABASE_URL")
    os.environ["DATABASE_URL"] = f"sqlite:///{db_path.as_posix()}"
    os.environ["ALLOW_SQLITE_FALLBACK"] = "true"

    # 1. Pastikan DB demo terisolasi sudah disiapkan SEBELUM app/desktop diimpor
    from tools.tutorial_seed import seed_tutorial_database

    if not args.skip_seed or not db_path.exists():
        seed_tutorial_database(str(db_path), source_db_url if args.source == "existing" else None)
    ctx_file = db_path.parent / "tutorial_context.json"
    tut_ctx = json.loads(ctx_file.read_text(encoding="utf-8")) if ctx_file.exists() else {}

    # 2. Jalankan FastAPI di thread lokal pada port privat bebas
    port, _server = _start_isolated_server(str(db_path))
    print(f"[Tutorial Server] Aktif pada http://127.0.0.1:{port} (DB: {db_path.name})")

    # 3. Luncurkan MainWindow & mulai perekaman tutorial
    from tools.tutorial_studio import TutorialDirector

    win = _launch_main_window(port, tut_ctx)
    director = TutorialDirector(win, out_dir)
    if args.mode == "pages":
        from tools.tutorial_pages import build_page_chapters

        chapters = build_page_chapters(win, {
            "close_extra_windows": _close_extra_windows,
            "find_first_toplevel": _find_first_toplevel,
            "find_view_in_top": _find_view_in_top,
            "find_widget_by_text": _find_widget_by_text,
            "pump_until": _pump_until,
            "select_row": _select_row,
            "walk_widgets": _walk_widgets,
            "tutorial_context": tut_ctx,
        })
    else:
        chapters = build_chapters(win)

    if args.only:
        tokens = [t.strip() for t in args.only.split(",") if t.strip()]
        selected = [c for c in chapters if any(t == c[0] or t in c[0] for t in tokens)]
    else:
        selected = chapters
    if not selected:
        raise SystemExit(f"Chapter '{args.only}' tidak ditemukan. Pilihan: {[c[0] for c in chapters]}")

    if args.clean_guides:
        ch_dir = director.work_dir / "chapters"
        if ch_dir.exists():
            for jf in ch_dir.glob("*.json"):
                jf.unlink(missing_ok=True)

    try:
        for slug, label, title, summary, fn in selected:
            director.record_chapter(slug, label, title, summary, fn)
        if not args.skip_guides:
            director.write_guides()
    finally:
        _close_extra_windows(win)
        try:
            win.destroy()
        except Exception:
            pass

    print(f"\nSelesai! {len(director.chapters)} video tutorial tersimpan di: {director.videos_dir}")
    if not args.skip_guides:
        print(f"Panduan Markdown: {out_dir / 'PANDUAN_LENGKAP_TOKOKU.md'}")
        print(f"Portal Pemutar  : {out_dir / 'index.html'}")


if __name__ == "__main__":
    main()
