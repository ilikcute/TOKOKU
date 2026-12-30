"""
Skenario Video Tutorial Per Halaman — Bagian A (Menu 1 s/d Menu 5: 27 Halaman).
"""

from __future__ import annotations

from typing import Callable, List, Tuple


def build_pages_a(win, h: dict) -> List[Tuple[str, str, str, str, Callable]]:
    import tkinter as tk
    from tkinter import ttk

    close_extra = h["close_extra_windows"]
    find_top = h["find_first_toplevel"]
    find_text = h["find_widget_by_text"]
    pump_until = h["pump_until"]
    select_row = h["select_row"]
    walk = h["walk_widgets"]
    tut_ctx = h.get("tutorial_context") or {}

    # =========================================================================
    # 1. MENU APLIKASI (3 HALAMAN)
    # =========================================================================
    def pg_01_01_dashboard(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        dash = win.views.get("dashboard")
        pump_until(ctx, lambda: bool(getattr(dash, "cards", None)), 4.0)
        try:
            dash.canvas_bg.yview_moveto(0.0)
        except Exception:
            pass

        ctx.beat(
            "Halaman Utama / Dashboard (Overview)",
            "Selamat datang di tutorial aplikasi TOKOKU POS. Halaman Dashboard menampilkan sepuluh kelompok menu atas, identitas cabang, jam WIB, indikator shift, serta ringkasan kinerja toko.",
            "Tampilan penuh Dashboard TOKOKU POS: menubar A–J, header toko, dan ringkasan KPI.",
            target=None, zoom=1.0, highlight=False, settle=0.55,
        )
        ctx.beat(
            "Bilah Header, Cabang & Indikator Shift Aktif",
            "Perhatikan bagian atas layar: tersedia identitas cabang aktif, jam real-time Waktu Indonesia Barat, tombol cepat Siaga, serta status terminal POS dan shift kasir.",
            "Zoom header: profil cabang aktif, jam WIB, tombol Siaga, dan status shift.",
            target=win.header, zoom=1.45, highlight=True, settle=0.45,
        )
        week_btn = (getattr(dash, "period_buttons", {}) or {}).get("week")
        today_btn = (getattr(dash, "period_buttons", {}) or {}).get("today")
        if hasattr(dash, "_set_period") and week_btn is not None:
            dash._set_period("week")
            ctx.pump(0.55)
        kpi_box = week_btn.master if week_btn is not None else getattr(dash, "lbl_kpi_title", dash)
        kpi_cards = list((getattr(dash, "cards", {}) or {}).values())
        kpi_target = [kpi_box, *kpi_cards] if kpi_cards else dash
        ctx.beat(
            "Simulasi Filter Periode & Kartu KPI Omset",
            "Mari coba mengganti periode ke Minggu Ini. Seluruh kartu KPI omset, margin laba, jumlah struk, dan nilai kas langsung memperbarui angka mengikuti rentang waktu pilihan.",
            "Zoom kartu KPI (Minggu Ini): omset, margin, jumlah nota, & posisi kas laci.",
            target=kpi_target, zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        if hasattr(dash, "_set_period") and today_btn is not None:
            dash._set_period("today")
            ctx.pump(0.45)

        try:
            dash.canvas_bg.yview_moveto(0.28)
        except Exception:
            pass
        ctx.pump(0.4)
        chart_target = getattr(dash, "chart_box", None) or dash
        ctx.beat(
            "8 Kartu Pintasan Cepat & Grafik Tren Penjualan",
            "Di bagian tengah tersedia delapan kartu pintasan cepat menuju POS, Retur, Shift, hingga Promosi, beserta grafik tren penjualan tujuh hari dan kategori terlaris.",
            "Zoom Grafik Tren Penjualan & Pintasan Cepat operasional tanpa membuka dropdown menu.",
            target=chart_target, zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        try:
            dash.canvas_bg.yview_moveto(0.0)
        except Exception:
            pass
        ctx.beat(
            "Ringkasan Halaman Utama Dashboard",
            "Kembali ke tampilan utuh. Dashboard merangkum kesehatan toko setiap hari agar pemilik dan kasir cepat mengambil keputusan.",
            "Zoom out penuh: Dashboard operasional siap dipakai memulai aktivitas toko.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.5,
        )
        close_extra(win)

    def pg_01_02_mode_siaga(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)
        ctx.beat(
            "Tombol Kunci Layar Mode Siaga [Ctrl+L]",
            "Ketika kasir perlu meninggalkan meja kasir sebentar, tekan tombol Siaga di sudut kanan atas atau pintasan keyboard Ctrl L untuk mengunci aplikasi tanpa menutup sesi shift.",
            "Klik tombol Siaga [Ctrl+L] di pojok kanan header untuk mengunci terminal.",
            target=find_text(win.header, "Siaga") or win.header, zoom=1.65, click=True, highlight=True, settle=0.45,
        )
        win.enter_standby_mode()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        st_dlg = find_top(win)
        ctx.beat(
            "Tampilan Layar Terkunci (Mode Siaga)",
            "Seluruh layar tertutup aman sehingga orang lain tidak dapat mengakses kasir maupun laporan selama terminal ditinggal.",
            "Zoom out penuh: seluruh jendela utama terkunci oleh dialog Mode Siaga.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        st_target = [getattr(st_dlg, "ent_password", None), getattr(st_dlg, "btn_unlock", None)] if st_dlg else None
        def _type_standby(rec):
            if st_dlg is not None and hasattr(st_dlg, "ent_password"):
                rec.type_text(st_dlg.ent_password, "admin123", chars_per_snap=1, hold_frames=3, target=st_dlg.ent_password)
                rec.press_key("Enter", hold_frames=10, target=getattr(st_dlg, "btn_unlock", st_dlg))
            else:
                rec.snap(hold_frames=8, target=st_dlg)
        ctx.action_beat(
            "Masukkan Password & Buka Kunci Terminal",
            "Untuk kembali bertugas, klik kolom kata sandi, ketik kata sandi akun aktif satu per satu, lalu klik tombol Buka Kunci atau tekan tombol Enter.",
            "Ketik password akun aktif lalu klik Buka Kunci atau tekan [Enter].",
            run_fn=_type_standby,
            target=st_target if all(st_target or []) else st_dlg, zoom=1.55, highlight=True,
        )
        close_extra(win)
        ctx.beat(
            "Mode Siaga Selesai",
            "Terminal langsung kembali ke halaman kerja sebelumnya dengan seluruh transaksi dan shift tetap aman.",
            "Layar kembali aktif seperti semula tanpa mengganggu sesi shift kasir.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_01_03_aktivasi_aplikasi(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)
        win._open_activation_dialog(is_mandatory=False)
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        act_dlg = find_top(win)
        ctx.beat(
            "Halaman Aktivasi Aplikasi (Overview)",
            "Menu Aktivasi Aplikasi menampilkan informasi identitas perangkat keras komputer kasir, status masa aktif lisensi, serta fasilitas pembaruan file lisensi resmi.",
            "Jendela Aktivasi Aplikasi: cek status lisensi dan Hardware ID komputer stasiun.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctx.beat(
            "Zoom Status Lisensi & Hardware ID Perangkat",
            "Perhatikan kotak status lisensi dan kode Hardware ID unik. Salin kode ini bila meminta aktivasi lisensi ke admin atau klik Muat File Lisensi untuk mengimpor berkas lisensi resmi.",
            "Zoom detail Hardware ID stasiun, status trial/aktif, & tombol impor berkas .lic.",
            target=getattr(act_dlg, "status_card", act_dlg), zoom=1.50, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Aktivasi Aplikasi Selesai",
            "Setelah berkas lisensi dimuat, masa aktif aplikasi langsung terverifikasi otomatis tanpa perlu memasang ulang program.",
            "Zoom out penutup: status lisensi aplikasi dapat dipantau kapan saja dari menu Aplikasi.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 2. MENU PENJUALAN (4 HALAMAN)
    # =========================================================================
    def _short_name(name, limit: int = 26) -> str:
        name = " ".join(str(name or "").split()).title()
        return name if len(name) <= limit else name[:limit].rsplit(" ", 1)[0]

    def _rp(val) -> str:
        return "Rp " + f"{int(round(val)):,}".replace(",", ".")

    def pg_02_01_kasir_pos(ctx):
        close_extra(win)
        win.switch_to_tab("pos")
        # switch_to_tab membuat view secara tertunda (lazy); tunggu instansnya ada
        pump_until(ctx, lambda: win.views.get("pos") is not None, 5.0)
        pos_v = win.views.get("pos")
        pump_until(
            ctx,
            lambda: bool(
                getattr(pos_v, "products", None)
                and getattr(pos_v, "active_promotions", None)
                and getattr(pos_v, "customers", None)
            ),
            5.0,
        )
        try:
            pos_v.cart.clear()
            pos_v.ent_customer.delete(0, "end")
            pos_v.ent_customer.insert(0, "Umum")
            pos_v._lookup_customer("Umum")
            pos_v.render_cart()
        except Exception:
            pass

        # Barcode & nama dari salinan data eksisting (fallback: produk contoh seeder dummy)
        buy_bc = tut_ctx.get("promo_buy_barcode", "8992388110013")
        sec_bc = tut_ctx.get("second_barcode", "8992745100010")
        buy_nm = _short_name(tut_ctx.get("promo_buy_name", "Teh Botol"))
        sec_nm = _short_name(tut_ctx.get("second_name", "Chitato"))
        rew_nm = _short_name(tut_ctx.get("promo_reward_name", "Indomie"))
        has_promo = bool(getattr(pos_v, "active_promotions", None))
        card_cust = pos_v.ent_customer.master.master
        scan_ent = getattr(pos_v, "ent_scan", None)
        totals_card = pos_v.lbl_grand_total.master.master
        method_card = pos_v.btn_pay_methods["CASH"].master.master.master if getattr(pos_v, "btn_pay_methods", None) else totals_card

        ctx.beat(
            "Layar Transaksi Kasir POS [F1]",
            "Selamat datang di tutorial Layar Kasir sesuai SOP. Tekan F1 untuk membuka layar ini. "
            "Di sisi kiri tersedia daftar promo aktif, keranjang belanja, dan kolom scan barang. "
            "Di sisi kanan tersedia data member, metode bayar, dan rincian tagihan.",
            "Layar Kasir [F1]: **Promo & Keranjang** di kiri, **Member & Pembayaran** di kanan.",
            target=None, zoom=1.0, highlight=False, settle=0.55,
        )

        # SOP 1: Tanya kartu member (scan barcode kartu / cari di halaman member / tawarkan buat baru)
        def _live_member(rec):
            rec.press_key("F9", lambda: pos_v.ent_customer.focus_set(), hold_frames=8, target=card_cust, settle_after=0.12)
            rec.type_text(
                pos_v.ent_customer, "MBR-001", clear_first=True,
                chars_per_snap=1, hold_frames=2, target=card_cust,
                on_change=lambda: pos_v._lookup_customer(pos_v.ent_customer.get().strip()),
            )
            btn_pick = find_text(card_cust, "Pilih")
            rec.click(btn_pick or card_cust, lambda: pos_v._show_customer_picker(), hold_frames=10, settle_after=0.25)
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            pick_dlg = find_top(win)
            if pick_dlg is not None:
                pick_entry = next((w for w in walk(pick_dlg) if isinstance(w, tk.Entry)), None)
                pick_tree = next((w for w in walk(pick_dlg) if isinstance(w, ttk.Treeview)), None)
                if pick_entry is not None:
                    rec.type_text(pick_entry, "Budi", clear_first=True, chars_per_snap=1, hold_frames=2, target=pick_dlg)
                if pick_tree is not None:
                    select_row(pick_tree, 0)
                rec.snap(hold_frames=12, target=pick_dlg, settle=0.2)
                btn_ok = find_text(pick_dlg, "Pilih Member")
                if btn_ok is not None:
                    rec.click(btn_ok, lambda: btn_ok.invoke(), hold_frames=8, settle_after=0.25)
            if find_top(win) is not None:
                close_extra(win)
            pump_until(ctx, lambda: getattr(pos_v, "selected_customer", None) is not None, 2.5)
            rec.snap(hold_frames=12, target=card_cust, settle=0.2)

        ctx.action_beat(
            "SOP 1: Tanya & Cek Kartu Member [F9]",
            "Langkah pertama SOP kasir: sapa pelanggan dan tanyakan apakah sudah memiliki kartu member. "
            "Jika punya, tekan tombol F9 lalu pindai barcode kartu member, atau klik Pilih untuk mencarinya di daftar member. "
            "Jika belum punya, tawarkan pembuatan member baru; bila belum bersedia, biarkan Umum dan langsung lanjut scan barang.",
            "Tekan [F9]: scan **barcode member** atau klik **Pilih**; bila belum bersedia biarkan **Umum**.",
            run_fn=_live_member,
            target=card_cust, zoom=1.0, highlight=True,
        )

        # SOP 2: Mulai scan barang belanjaan satu per satu sampai barang terakhir
        def _live_scan(rec):
            rec.press_key("F2", lambda: pos_v.focus_scanner(), hold_frames=8, target=pos_v.row_input, settle_after=0.12)
            if scan_ent is not None and getattr(pos_v, "products", None):
                for idx_sc, sm_bc in enumerate((buy_bc, buy_bc, sec_bc)):
                    step_ch = 2 if idx_sc == 0 else 4
                    rec.type_text(
                        scan_ent, sm_bc, clear_first=True,
                        chars_per_snap=step_ch, hold_frames=2, target=pos_v.row_input,
                    )
                    prev_qty = sum(float(it.get("qty", 0)) for it in getattr(pos_v, "cart", []) if not it.get("is_reward"))
                    def _do_enter():
                        pos_v._on_enter_pressed()
                        pump_until(
                            ctx,
                            lambda: sum(float(it.get("qty", 0)) for it in getattr(pos_v, "cart", []) if not it.get("is_reward")) > prev_qty,
                            2.5,
                        )
                    rec.press_key("Enter", _do_enter, hold_frames=8, target=pos_v.row_input, settle_after=0.25)
            pump_until(ctx, lambda: len(getattr(pos_v, "cart", [])) >= 2 and getattr(pos_v, "server_pricing_valid", False), 4.5)
            rec.snap(hold_frames=10, target=pos_v.row_input, settle=0.2)

        ctx.action_beat(
            "SOP 2: Scan Barang Sampai Item Terakhir [F2]",
            f"Setelah data member selesai, tekan F2 atau klik kolom Barang. Pindai atau ketik seluruh barang belanjaan satu per satu hingga item terakhir, "
            f"misalnya dua {buy_nm} dan satu {sec_nm}, lalu tekan Enter pada setiap barang.",
            f"Tekan [F2] → scan/ketik semua barang hingga terakhir: 2× **{buy_nm}** + 1× **{sec_nm}**.",
            run_fn=_live_scan,
            target=pos_v.row_input, zoom=1.45, highlight=True,
        )

        # SOP 3: Tawarkan promosi aktif sebelum ke pembayaran
        if has_promo:
            def _live_offer_promo(rec):
                btn_det = find_text(pos_v.frame_promo, "Detail Promosi")
                rec.click(btn_det or pos_v.frame_promo, lambda: pos_v.open_promo_detail_modal(pos_v.active_promotions[0]), hold_frames=10, settle_after=0.3)
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                promo_dlg = find_top(win)
                if promo_dlg is not None:
                    rec.snap(hold_frames=14, target=promo_dlg, settle=0.25)
                close_extra(win)
                rec.press_key("F2", lambda: pos_v.focus_scanner(), hold_frames=6, target=pos_v.row_input, settle_after=0.12)
                if scan_ent is not None:
                    rec.type_text(scan_ent, buy_bc, clear_first=True, chars_per_snap=3, hold_frames=2, target=pos_v.row_input)
                    prev_qty = sum(float(it.get("qty", 0)) for it in getattr(pos_v, "cart", []) if not it.get("is_reward"))
                    def _add_promo_item():
                        pos_v._on_enter_pressed()
                        pump_until(
                            ctx,
                            lambda: sum(float(it.get("qty", 0)) for it in getattr(pos_v, "cart", []) if not it.get("is_reward")) > prev_qty,
                            2.5,
                        )
                    rec.press_key("Enter", _add_promo_item, hold_frames=10, target=pos_v.row_input, settle_after=0.3)
                pump_until(ctx, lambda: getattr(pos_v, "server_pricing_valid", False), 4.0)
                rec.snap(hold_frames=10, target=pos_v.frame_promo, settle=0.2)

            promo_narr = (
                f"Sebelum masuk pembayaran, periksa panel Mekanisme Promo di sisi kiri dan tawarkan promosi aktif kepada pelanggan. "
                f"Saat ini tersedia promo Beli 3 {buy_nm} Gratis 1 {rew_nm}. "
                f"Tanyakan apakah pelanggan ingin menambah satu {buy_nm} agar mendapat hadiah gratis; jika tidak langsung lanjut bayar, jika setuju scan satu item tambahannya."
            )
            promo_cap = f"Tawarkan promo aktif (**Beli 3 {buy_nm} Gratis 1 {rew_nm}**) sebelum lanjut pembayaran."
            ctx.action_beat(
                "SOP 3: Tawarkan Promosi Aktif ke Pelanggan",
                promo_narr, promo_cap,
                run_fn=_live_offer_promo,
                target=pos_v.frame_promo, zoom=1.0, highlight=True,
            )
        else:
            ctx.beat(
                "SOP 3: Periksa Promosi Aktif Sebelum Bayar",
                "Sebelum masuk ke pembayaran, periksa panel Mekanisme Promo di sisi kiri untuk memastikan apakah ada promosi aktif yang dapat ditawarkan kepada pelanggan.",
                "Periksa panel **Mekanisme Promo** di sisi kiri sebelum masuk ke pembayaran.",
                target=pos_v.frame_promo, zoom=1.22, highlight=True, settle=0.45,
            )

        if has_promo:
            cart_narr = (
                f"Sekarang lihat tabel keranjang belanja. Karena syarat beli tiga {buy_nm} terpenuhi, "
                f"sistem otomatis menambahkan satu {rew_nm} gratis di baris hijau lengkap dengan potongan member tanpa perlu diketik manual."
            )
            cart_cap = f"Promo **Beli 3 Gratis 1** aktif otomatis: **{rew_nm}** gratis masuk ke keranjang."
        else:
            cart_narr = "Sekarang lihat tabel keranjang belanja. Setiap barang yang Anda scan langsung tampil lengkap dengan jumlah, harga satuan, dan subtotalnya."
            cart_cap = "Keranjang belanja: **jumlah, harga, dan subtotal** tiap barang tampil otomatis."
        ctx.beat(
            "Periksa Keranjang Belanja & Promo Otomatis",
            cart_narr, cart_cap,
            target=[pos_v.frame_promo, pos_v.cart_tree], zoom=1.22, highlight=True, settle=0.45,
        )

        # SOP 4: Konfirmasi ulang total tagihan, detail promo, & tanyakan metode pembayaran
        ctx.beat(
            "SOP 4: Konfirmasi Total Tagihan, Promo & Metode Bayar",
            "Konfirmasi ulang seluruh belanjaan pelanggan sebelum memproses bayar. "
            "Bacakan subtotal, detail potongan diskon member dan promo gratis yang didapat, pajak PPN bila berlaku, serta total akhir. "
            "Setelah pelanggan setuju, tanyakan ingin membayar menggunakan Tunai, QRIS, Debit, atau metode lainnya.",
            "Konfirmasi **Total Tagihan + detail promo/member**, lalu tanyakan **metode pembayaran**.",
            target=[totals_card, method_card], zoom=1.42, highlight=True, settle=0.45,
        )

        def _live_qris(rec):
            def _to_qris():
                pos_v.set_payment_method("QRIS")
                pump_until(ctx, lambda: bool(getattr(pos_v, "_inline_qris_photo", None) or pos_v.frame_qris_qr_box.winfo_ismapped()), 3.5)
            rec.press_key("F8", _to_qris, hold_frames=14, target=pos_v.frame_noncash_input.master, settle_after=0.4)

        ctx.action_beat(
            "Simulasi Metode Non-Tunai QRIS [F8]",
            "Jika pelanggan memilih QRIS, tekan tombol F8 atau klik tombol QRIS. Kode QR resmi toko langsung tampil dengan nominal terkunci sesuai total belanja. Pastikan dana sudah masuk di aplikasi merchant sebelum menekan Bayar.",
            "Tekan [F8] **QRIS**: kode QR bernominal otomatis tampil; verifikasi dana masuk di aplikasi merchant.",
            run_fn=_live_qris,
            target=pos_v.frame_noncash_input.master, zoom=1.55, highlight=True,
        )

        pump_until(ctx, lambda: getattr(pos_v, "server_pricing_valid", False), 2.5)
        total = float(pos_v._get_grand_total() or 0)
        quick = next((v for v in (50000, 100000, 200000) if v >= total), max(50000, int((total // 10000 + 1) * 10000)))
        quick_str = str(int(round(quick)))
        quick_txt = _rp(quick)

        def _live_cash(rec):
            rec.press_key("F4", lambda: pos_v.set_payment_method("CASH"), hold_frames=10, target=pos_v.frame_cash_input, settle_after=0.25)
            rec.type_text(
                pos_v.ent_cash_paid, quick_str, clear_first=True,
                chars_per_snap=1, hold_frames=3, target=[pos_v.frame_cash_input, pos_v._box_change],
                on_change=lambda: pos_v._on_cash_paid_change(),
            )
            rec.snap(hold_frames=12, target=[pos_v.frame_cash_input, pos_v._box_change], settle=0.25)

        ctx.action_beat(
            "Pilih Tunai [F4], Ketik Nominal Bayar & Cek Kembalian",
            f"Jika pelanggan memilih tunai, tekan tombol F4, lalu ketik nominal uang yang diterima, misalnya {quick_txt}. Perhatikan kotak hijau di bawah langsung menghitung besar uang kembaliannya.",
            f"Tekan [F4] **Tunai** → ketik **{quick_txt}** → kotak hijau langsung menghitung **Kembalian**.",
            run_fn=_live_cash,
            target=[pos_v.frame_cash_input, pos_v._box_change], zoom=1.55, highlight=True,
        )

        def _live_pay(rec):
            rec.click(pos_v.btn_execute_pay, hold_frames=6, settle_after=0.15)
            def _do_pay():
                pos_v._do_execute_checkout()
                pump_until(ctx, lambda: (not getattr(pos_v, "is_checking_out", False) and find_top(win) is not None), 6.0)
            rec.press_key("F12", _do_pay, hold_frames=14, target=pos_v.btn_execute_pay, settle_after=0.35)

        ctx.action_beat(
            "Selesaikan Transaksi & Cetak Struk [F12]",
            "Setelah jumlah uang dipastikan sesuai, klik tombol hijau Bayar dan Cetak Struk atau tekan tombol F12. Sistem otomatis menyimpan transaksi, memotong stok barang, menambahkan poin member, dan mencetak struk.",
            "Klik tombol hijau atau tekan [F12] untuk **Bayar & Cetak Struk**.",
            run_fn=_live_pay,
            target=pos_v.btn_execute_pay, zoom=1.60, highlight=True,
        )
        chg_dlg = find_top(win)
        if chg_dlg is not None:
            ctx.beat(
                "Layar Kembalian, Serahkan Struk & Salam Penutup",
                "Usai pembayaran berhasil, layar kembalian tampil lengkap dengan saran lembar pecahan dari laci. Serahkan uang kembalian beserta struk belanja, ucapkan terima kasih, lalu tekan Enter untuk melayani pelanggan berikutnya.",
                "Serahkan **kembalian & struk**; tekan [Enter] untuk transaksi baru.",
                target=chg_dlg, zoom=1.35, highlight=True, settle=0.45,
            )
        close_extra(win)
        win.close_pos_view()
        ctx.beat(
            "Transaksi Kasir POS Selesai",
            "Selesai. Seluruh tahapan SOP kasir mulai dari cek member, scan barang, penawaran promo, konfirmasi tagihan, hingga pembayaran sudah tercatat rapi. "
            "Layar Kasir siap melayani pelanggan berikutnya.",
            "Transaksi SOP selesai: **poin member, stok, dan jurnal penjualan** tercatat otomatis.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )

    def pg_02_02_retur_penjualan(ctx):
        close_extra(win)
        win.switch_to_tab("sales_return")
        ret_v = win.views.get("sales_return")
        ctx.pump(0.55)
        ctx.beat(
            "Halaman Retur Penjualan Kasir [F6] (Overview)",
            "Selamat datang di halaman Retur Penjualan Konsumen. Halaman ini dipakai ketika pelanggan mengembalikan barang dengan mencari nomor nota asal, mencentang item retur, lalu memproses refund.",
            "Halaman Retur Penjualan [F6]: cari struk transaksi, pilih item retur, & proses refund.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        demo_trx_no = None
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
                "Simulasi Cari Nomor Struk Asal",
                "Ketik atau pindai nomor nota struk pelanggan ke kotak pencarian di atas lalu klik Cari Nota untuk memanggil seluruh item belanjaannya.",
                "Zoom kotak pencarian struk: isi nomor nota dummy lalu klik Cari Nota.",
                target=[ret_v.ent_trx_no, ret_v.btn_search], zoom=1.68, click=True, highlight=True, settle=0.4,
            )
            ret_v._do_search_transaction()
            pump_until(ctx, lambda: bool(ret_v.tree.get_children()), 4.5)
            ret_rows = ret_v.tree.get_children()
            if ret_rows:
                target_iid = ret_rows[1] if len(ret_rows) >= 2 else ret_rows[0]
                ret_v.tree.selection_set(target_iid)
                ret_v.tree.focus(target_iid)
                ret_v._toggle_selected_item()
                ctx.pump(0.3)
                ctx.beat(
                    "Pilih Item & Kuantitas yang Diretur",
                    "Zoom out ke tabel rincian nota: centang barang yang dikembalikan pembeli dan atur kuantitas returnya agar nilai pengembalian otomatis terhitung.",
                    "Centang item retur pada tabel; jumlah refund dihitung proporsional otomatis.",
                    target=ret_v.tree, zoom=1.36, click=True, highlight=True, settle=0.45,
                )
                ret_v.cb_reason.set("Kemasan Bocor / Pecah")
                ret_v.ent_notes.delete(0, "end")
                ret_v.ent_notes.insert(0, "Kemasan rusak saat diterima pembeli (Demo)")
                ctx.pump(0.3)
                ctx.beat(
                    "Isi Alasan Retur, Metode Refund & Eksekusi",
                    "Pilih alasan pengembalian dan metode pengembalian dana tunai atau non-tunai, pastikan Total Refund sesuai, lalu klik Proses Retur untuk membalik stok dan kas secara otomatis.",
                    "Zoom panel refund: isi alasan, metode pengembalian dana, lalu klik Proses Retur.",
                    target=[ret_v.cb_refund_method, ret_v.lbl_total_refund.master, ret_v.btn_submit_return],
                    zoom=1.65, click=True, highlight=True, settle=0.45,
                )
                ret_v._submit_return()
                pump_until(ctx, lambda: str(ret_v.btn_submit_return.cget("state")) == "normal", 5.0)
                ctx.pump(0.45)
        close_extra(win)
        ctx.beat(
            "Retur Penjualan Kasir Selesai",
            "Barang retur kembali masuk ke saldo persediaan dan catatan pengeluaran dana refund langsung tersinkron dengan shift aktif.",
            "Zoom out penutup: Retur penjualan selesai diproses & tercatat di laporan.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.5,
        )

    def pg_02_03_shift_kasir(ctx):
        close_extra(win)
        win.switch_to_tab("shift")
        sh_v = win.views.get("shift")
        pump_until(ctx, lambda: bool(getattr(sh_v, "shift_history", None)), 4.0)
        ctx.beat(
            "Halaman Manajemen Sesi Shift Kasir (Overview)",
            "Halaman Sesi Shift Kasir memantau status shift aktif hari ini, modal awal laci, total penjualan tunai maupun non-tunai, aksi buka tutup shift, serta tabel riwayat shift.",
            "Layar Manajemen Shift: status shift berjalan, ringkasan kas laci, & riwayat shift.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        sh_metrics = getattr(sh_v, "metrics_frame", None) or getattr(sh_v, "active_frame", sh_v)
        ctx.beat(
            "Pantau Modal Float & Estimasi Uang Laci Real-Time",
            "Perhatikan panel metrik shift di atas: modal awal, pemasukan penjualan tunai, QRIS, debit, dan kas yang seharusnya berada di laci diperbarui seketika setiap ada transaksi.",
            "Zoom metrik shift: pantau modal awal, omset tiap metode bayar, dan target uang laci.",
            target=sh_metrics, zoom=1.52, highlight=True, settle=0.45,
        )
        first_sh = sh_v.tree_history.get_children()
        if first_sh:
            sh_v.tree_history.selection_set(first_sh[0])
            sh_v.tree_history.focus(first_sh[0])
        ctx.beat(
            "Pilih Riwayat Shift & Tinjau X-Report",
            "Pada tabel riwayat shift di bagian bawah, klik baris shift untuk melihat X-Report sementara atau memeriksa rincian transaksi selama shift berlangsung.",
            "Zoom tabel Riwayat Shift untuk memilih sesi dan mencetak X-Report.",
            target=sh_v.tree_history, zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if first_sh and hasattr(sh_v, "_view_selected_x_report"):
            sh_v._view_selected_x_report()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            x_dlg = find_top(win)
            if x_dlg is not None:
                ctx.beat(
                    "Pratinjau Laporan X-Report Shift Kasir",
                    "Inilah laporan X-Report lengkap yang dapat dicetak sewaktu-waktu saat pergantian shift tanpa menghentikan operasional.",
                    "Zoom out ke pratinjau X-Report: rincian omset & rekonsiliasi saldo kas sementara.",
                    target=x_dlg, zoom=1.28, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.pump(0.35)
        sh_v.open_close_shift_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 4.0)
        close_dlg = find_top(win)
        if close_dlg is not None:
            try:
                exp_val = float((win.active_shift or {}).get("expected_cash_drawer", 500000) or 500000)
                entries_c = [w for w in walk(close_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                if entries_c:
                    val_str = str(int(round(exp_val)))
                    entries_c[0].delete(0, "end")
                    entries_c[0].insert(0, val_str)
                    entries_c[0].event_generate("<KeyRelease>")
                    ctx.pump(0.25)
            except Exception:
                pass
            ctx.beat(
                "Simulasi Isi Uang Fisik Tutup Shift [F7]",
                "Di akhir jam kerja, buka Tutup Shift lalu masukkan nominal uang tunai fisik hasil hitung di laci. Sistem langsung menampilkan status klop atau selisih kas sebelum dikunci.",
                "Zoom dialog Tutup Shift [F7]: masukkan hitung fisik uang laci untuk rekonsiliasi akhir.",
                target=getattr(close_dlg, "card_container", close_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        close_extra(win)
        ctx.beat(
            "Manajemen Shift Kasir Selesai",
            "Dengan alur Buka Shift, pemantauan X-Report, hingga Tutup Shift teraudit, pengelolaan uang laci tiap kasir tetap tertib dan transparan.",
            "Zoom out penutup: Pengelolaan sesi shift kasir tercatat rapi dan akurat.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.5,
        )

    def pg_02_04_kas_masuk_keluar(ctx):
        close_extra(win)
        win.switch_to_tab("shift")
        sh_v = win.views.get("shift")
        pump_until(ctx, lambda: bool(getattr(sh_v, "shift_history", None)), 4.0)
        ctx.beat(
            "Akses Mutasi Kas Laci Non-POS (BKM / BKK)",
            "Untuk mencatat uang masuk atau uang keluar dari laci kasir di luar transaksi penjualan, gunakan menu Kas Masuk dan Kas Keluar Laci.",
            "Dari halaman Shift atau Menu Penjualan, buka form Mutasi Kas Laci Non-POS.",
            target=getattr(sh_v, "btn_cash_mov", sh_v), zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        sh_v.open_cash_movement_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        bkk_dlg = find_top(win)
        bkk_save = None
        if bkk_dlg is not None:
            combos = [w for w in walk(bkk_dlg.card_container) if isinstance(w, ttk.Combobox)]
            entries = [w for w in walk(bkk_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
            buttons = [w for w in walk(bkk_dlg.bottom_bar) if hasattr(w, "invoke")]
            bkk_save = buttons[-1] if buttons else None

            def _live_bkk(rec):
                if combos:
                    combos[0].set("Pembelian Plastik Kresek, Lakban & Kertas Thermal")
                    rec.snap(hold_frames=6, target=combos[0], settle=0.15)
                if len(entries) >= 3:
                    rec.type_text(entries[0], "35000", chars_per_snap=1, hold_frames=3, target=entries[0])
                    rec.type_text(entries[1], "Toko ATK Jaya", chars_per_snap=2, hold_frames=2, target=entries[1])
                    rec.type_text(entries[2], "Beli 3 roll kertas struk thermal 80mm", chars_per_snap=4, hold_frames=1, target=entries[2])
                rec.snap(hold_frames=10, target=getattr(bkk_dlg, "card_container", bkk_dlg), settle=0.2)

            ctx.action_beat(
                "Isi Form BKK / BKM Laci Secara Bertahap",
                "Pilih kategori pengeluaran seperti pembelian kertas thermal, ketik nominal tiga puluh lima ribu rupiah, ketik nama penerima, lalu tulis keterangan transaksi dengan jelas.",
                "Pilih kategori → ketik nominal **Rp 35.000** → isi penerima & catatan.",
                run_fn=_live_bkk,
                target=getattr(bkk_dlg, "card_container", bkk_dlg), zoom=1.42, highlight=True,
            )
        else:
            ctx.beat(
                "Simulasi Isi Data BKK / BKM Laci",
                "Pilih jenis arus kas, pilih kategori pengeluaran seperti pembelian kertas thermal, masukkan nominal tiga puluh lima ribu rupiah, serta nama penerima dan catatannya.",
                "Form BKK/BKM: isi kategori, nominal **Rp 35.000**, penerima, & keterangan.",
                target=bkk_dlg, zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        if bkk_save is not None:
            ctx.beat(
                "Simpan & Terbitkan Slip Bukti Kas",
                "Klik Simpan untuk langsung memotong saldo laci kasir sekaligus menerbitkan slip Bukti Kas bernomor urut.",
                "Zoom tombol Simpan: simpan mutasi kas non-POS ke database dan jurnal.",
                target=bkk_save, zoom=1.82, click=True, highlight=True, settle=0.35,
            )
            try:
                bkk_save.invoke()
            except Exception:
                pass
            pump_until(ctx, lambda: (find_top(win) is not None and find_top(win) is not bkk_dlg), 4.0)
            v_dlg = find_top(win)
            if v_dlg is not None and v_dlg is not bkk_dlg:
                ctx.beat(
                    "Pratinjau Slip Thermal Bukti Kas Keluar",
                    "Inilah slip Bukti Kas Keluar resmi bernomor voucher unik yang siap dicetak pada printer kasir sebagai arsip laci.",
                    "Zoom out pratinjau slip BKK resmi siap cetak untuk pertanggungjawaban kas.",
                    target=v_dlg, zoom=1.28, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Kas Masuk & Keluar Laci Selesai",
            "Setiap mutasi kas non-POS terhitung otomatis ke target kas laci saat kasir melakukan tutup shift.",
            "Zoom out penutup: Mutasi kas BKM/BKK tersinkron dengan rekonsiliasi shift.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 3. MENU OPERASIONAL (8 HALAMAN)
    # =========================================================================
    def pg_03_01_stock_opname_kkso(ctx):
        close_extra(win)
        win.switch_to_tab("inventory")
        inv_v = win.views.get("inventory")
        pump_until(ctx, lambda: bool(inv_v.tree.get_children()), 4.5)

        ctx.beat(
            "Halaman Inventori & Stock Opname (Overview)",
            "Selamat datang di panduan halaman Stock Opname Fisik KKSO. Di halaman ini Anda memantau stok display, stok gudang, nilai aset persediaan, serta mengelola sesi audit fisik toko.",
            "Halaman Manajemen Inventori & Stock Opname: pantau posisi stok toko dan status KKSO aktif.",
            target=None, zoom=1.0, highlight=False, settle=0.55,
        )
        inv_top = [w for w in [getattr(inv_v, "btn_kkso_start", None), getattr(inv_v, "kkso_banner_frame", None)] if w is not None and w.winfo_ismapped()] or inv_v
        ctx.beat(
            "Status Sesi KKSO Aktif & Kontrol Opname",
            "Perhatikan bilah atas dan banner hijau. Saat sesi KKSO berjalan, tombol Input Fisik dan Rekonsiliasi langsung siap dipakai tanpa menghentikan kasir.",
            "Zoom kontrol KKSO: status sesi opname aktif beserta tombol Input Fisik & Rekonsiliasi.",
            target=inv_top, zoom=1.48, click=True, highlight=True, settle=0.45,
        )

        inv_v.open_start_kkso_dialog()
        pump_until(ctx, lambda: find_top(win) is not None, 3.5)
        st_dlg = find_top(win)
        if st_dlg is not None and hasattr(st_dlg, "cb_scope"):
            try:
                st_dlg.cb_scope.current(2)
                st_dlg._on_scope_change()
                ctx.pump(0.35)
                if hasattr(st_dlg, "cb_cat") and st_dlg.cb_cat.cget("values"):
                    st_dlg.cb_cat.current(0)
                if hasattr(st_dlg, "ent_notes"):
                    st_dlg.ent_notes.delete(0, "end")
                    st_dlg.ent_notes.insert(0, "Opname Dummy Per Kategori (Makanan Ringan)")
                ctx.pump(0.35)
            except Exception:
                pass
        ctx.beat(
            "Pilih Cakupan KKSO: Toko, Per Rak, atau Per Kategori",
            "Saat memulai sesi baru, Anda bebas memilih cakupan keseluruhan stok toko, khusus satu rak display, atau per kategori produk saja, lalu mengisi catatan audit sebelum mengunci saldo awal.",
            "Pilih cakupan opname: Seluruh Toko, Per Rak Display, atau Per Kategori Produk.",
            target=getattr(st_dlg, "card_container", st_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.pump(0.35)

        if getattr(inv_v, "active_kkso", None) and hasattr(inv_v, "open_active_kkso_count"):
            inv_v.open_active_kkso_count()
            pump_until(ctx, lambda: find_top(win) is not None, 4.0)
            kkso_dlg = find_top(win)
            if kkso_dlg is not None:
                try:
                    if hasattr(kkso_dlg, "var_auto_sync"):
                        kkso_dlg.var_auto_sync.set(False)
                except Exception:
                    pass
                pump_until(ctx, lambda: bool(getattr(getattr(kkso_dlg, "tree", None), "get_children", lambda: [])()), 4.0)
                ctx.beat(
                    "Lembar Kerja Hitung Fisik KKSO Layar Penuh",
                    "Sekarang terbuka Lembar Hitung Fisik KKSO layar penuh. Seluruh daftar SKU yang dihitung tampil lengkap dengan pemisahan hitungan Fisik Toko dan Fisik Gudang.",
                    "Zoom out penuh: Lembar Hitung Fisik KKSO menampilkan progress dan daftar produk opname.",
                    target=None, zoom=1.0, highlight=False, settle=0.55,
                )
                kkso_bc = tut_ctx.get("second_barcode", "8992745100010")
                kkso_nm = _short_name(tut_ctx.get("second_name", "Chitato"))
                try:
                    if hasattr(kkso_dlg, "ent_scan"):
                        kkso_dlg.ent_scan.delete(0, "end")
                        kkso_dlg.ent_scan.insert(0, kkso_bc)
                        kkso_dlg._on_barcode_scanned()
                        ctx.pump(0.35)
                    if hasattr(kkso_dlg, "ent_disp_qty"):
                        kkso_dlg.ent_disp_qty.delete(0, "end")
                        kkso_dlg.ent_disp_qty.insert(0, "24")
                    if hasattr(kkso_dlg, "ent_wh_qty"):
                        kkso_dlg.ent_wh_qty.delete(0, "end")
                        kkso_dlg.ent_wh_qty.insert(0, "52")
                    ctx.pump(0.3)
                except Exception:
                    pass
                input_targets = [w for w in [
                    getattr(kkso_dlg, "ent_scan", None),
                    getattr(kkso_dlg, "ent_disp_qty", None),
                    getattr(kkso_dlg, "ent_wh_qty", None),
                    getattr(kkso_dlg, "btn_save_item", None),
                ] if w is not None] or kkso_dlg
                ctx.beat(
                    "Simulasi Scan Barcode & Input Fisik Toko/Gudang",
                    f"Mari uji pencatatan: ketik atau scan barcode {kkso_nm}, isi angka fisik rak display dua puluh empat dan fisik gudang lima puluh dua, lalu klik Simpan Hitung agar progress langsung bertambah.",
                    f"Zoom input: scan barcode **{kkso_bc}** ({kkso_nm}), isi qty display **24** & gudang **52**, klik **Simpan**.",
                    target=input_targets, zoom=1.75, click=True, highlight=True, settle=0.45,
                )
                try:
                    if hasattr(kkso_dlg, "_save_current_item_count"):
                        kkso_dlg._save_current_item_count()
                        pump_until(ctx, lambda: str(kkso_dlg.btn_save_item.cget("state")) == "normal", 4.5)
                        ctx.pump(0.35)
                except Exception:
                    pass

                if hasattr(kkso_dlg, "_open_qr_code_dialog"):
                    kkso_dlg._open_qr_code_dialog()
                    pump_until(ctx, lambda: (find_top(win) is not None and find_top(win) is not kkso_dlg), 3.5)
                    qr_dlg = find_top(win)
                    if qr_dlg is not None and qr_dlg is not kkso_dlg:
                        ctx.pump(0.55)
                        ctx.beat(
                            "Hitung Stok Paralel Lewat HP (Scan QR LAN)",
                            "Klik tombol Buka di HP untuk menampilkan kode QR tautan jaringan lokal. Beberapa petugas dapat memindai stok memakai kamera ponsel secara bersamaan dan hasilnya tersinkron otomatis ke PC.",
                            "Zoom modal QR HP: petugas toko dapat menghitung stok bersamaan dari browser HP.",
                            target=getattr(qr_dlg, "card_container", qr_dlg), zoom=1.45, click=True, highlight=True, settle=0.45,
                        )
                        try:
                            qr_dlg.destroy()
                        except Exception:
                            pass
                        ctx.pump(0.35)

                ctx.beat(
                    "Hasil Hitungan Tersimpan di Lembar KKSO",
                    "Kembali ke lembar utama KKSO: baris barang yang baru saja dihitung sekarang berubah statusnya beserta total kuantitas fisik gabungan yang tercatat rapi dengan waktu audit.",
                    f"Zoom out ke tabel KKSO: baris **{kkso_nm}** telah diperbarui hasil hitungnya secara real-time.",
                    target=kkso_dlg.tree, zoom=1.0, highlight=True, settle=0.45,
                )

        close_extra(win)
        ctx.pump(0.3)
        if getattr(inv_v, "active_kkso", None) and hasattr(inv_v, "open_active_kkso_reconciliation"):
            inv_v.open_active_kkso_reconciliation()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            recon_dlg = find_top(win)
            if recon_dlg is not None:
                pump_until(ctx, lambda: bool(getattr(recon_dlg, "recon_data", None) and getattr(recon_dlg, "tree", None) and recon_dlg.tree.get_children()), 5.0)
                ctx.beat(
                    "Draft Rekonsiliasi, Koreksi & Finalisasi Stok",
                    "Tahap akhir adalah Draft Rekonsiliasi. Sistem menghitung otomatis penjualan maupun barang masuk selama opname berjalan, lalu menampilkan selisih lebih, selisih kurang, serta nilai rupiahnya.",
                    "Zoom out layar Rekonsiliasi KKSO: bandingkan Saldo Sistem berjalan vs Total Fisik Final.",
                    target=None, zoom=1.0, highlight=False, settle=0.5,
                )
                select_row(recon_dlg.tree, 0)
                ctx.beat(
                    "Koreksi Hitung Ulang & Posting Penyesuaian",
                    "Bila ada selisih mencurigakan, klik Koreksi Hitung Ulang untuk audit revisi. Jika semua data sudah valid, klik Posting dan Finalisasi Penyesuaian Stok serta cetak Berita Acara resmi.",
                    "Zoom tombol Koreksi Selisih untuk audit ulang, lalu Finalisasi Penyesuaian Stok resmi.",
                    target=getattr(recon_dlg, "btn_recount", recon_dlg), zoom=1.72, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Stock Opname Selesai",
            "Demikian panduan halaman Stock Opname Fisik KKSO di TOKOKU POS, mulai pemilihan cakupan kategori atau rak, simulasi hitung dummy PC dan HP, hingga rekonsiliasi penyesuaian stok.",
            "Siklus halaman Stock Opname (KKSO) selesai — stok buku & jurnal penyesuaian selalu selaras.",
            target=None, zoom=1.0, highlight=False, settle=0.45, pause_after=0.5,
        )

    def pg_03_02_rekalkulasi_persediaan(ctx):
        close_extra(win)
        win.switch_to_tab("dashboard")
        ctx.pump(0.35)
        win._run_inventory_recalculation()
        pump_until(ctx, lambda: find_top(win) is not None, 3.0)
        rec_dlg = find_top(win)
        ctx.beat(
            "Halaman Rekalkulasi Saldo Persediaan (Overview)",
            "Utilitas Rekalkulasi dan Sinkronisasi Saldo Persediaan menghitung ulang stok fisik setiap produk di rak dan gudang agar seratus persen konsisten dengan riwayat mutasi kartu stok.",
            "Utilitas Rekalkulasi Saldo: sinkronkan saldo barang dari seluruh catatan mutasi ledger.",
            target=None, zoom=1.0, highlight=False, settle=0.45,
        )
        ctrl = [w for w in [getattr(rec_dlg, "cb_store", None), getattr(rec_dlg, "btn_start", None)] if w is not None] or rec_dlg
        ctx.beat(
            "Pilih Cabang & Jalankan Sinkronisasi Saldo",
            "Pilih cabang toko atau tanggal mulai audit lalu tekan tombol Mulai Rekalkulasi. Bilah kemajuan dan log audit di bawah langsung melaporkan jumlah barang yang tervalidasi.",
            "Zoom opsi cabang & tombol Mulai Rekalkulasi untuk menyinkronkan saldo stok.",
            target=ctrl, zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        close_extra(win)
        ctx.beat(
            "Rekalkulasi Saldo Persediaan Selesai",
            "Gunakan alat ini kapan saja pasca pemulihan data atau setelah pengunggahan transaksi offline.",
            "Zoom out penutup: integritas saldo persediaan selalu terjaga.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_03_cetak_price_tag(ctx):
        close_extra(win)
        win.switch_to_tab("pricetag")
        pt_v = win.views.get("pricetag")
        pump_until(ctx, lambda: bool(pt_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Cetak Price Tag Label Rak (Overview)",
            "Setiap perubahan harga jual atau promo aktif otomatis masuk ke Antrean Price Tag agar label harga di rak display selalu sesuai dengan harga kasir.",
            "Halaman Price Tag: pilih item antrean perubahan harga & pratinjau label rak.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        if hasattr(pt_v, "_select_all"):
            pt_v._select_all()
            ctx.pump(0.35)
        ctx.beat(
            "Simulasi Centang Antrean Label Harga",
            "Centang satu atau seluruh baris barang pada tabel sebelah kiri untuk langsung menyusun label harga yang siap dicetak.",
            "Zoom tabel antrean: pilih produk untuk memicu penyusunan mockup label rak otomatis.",
            target=pt_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        pt_preview = getattr(pt_v, "preview_canvas", None) or getattr(pt_v, "paper_workspace", pt_v)
        ctx.beat(
            "Pratinjau Kartu Price Tag, Harga Promo & Barcode",
            "Di sisi kanan terlihat hasil desain label lengkap dengan harga normal, harga coret promosi, masa berlaku promo, dan barcode rak yang siap dicetak ke printer label atau kertas A4.",
            "Zoom pratinjau kartu Price Tag lengkap dengan promo coret & barcode rak.",
            target=pt_preview, zoom=1.50, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Cetak Price Tag Selesai",
            "Cukup klik Cetak dan antrean label yang telah dicetak dapat ditandai selesai agar rak selalu rapi dan mutakhir.",
            "Zoom out penutup: Price Tag rak selalu akurat mengikuti perubahan harga terbaru.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_04_cetak_barcode(ctx):
        close_extra(win)
        win.switch_to_tab("barcode_print")
        bp_v = win.views.get("barcode_print")
        pump_until(ctx, lambda: bool(getattr(bp_v, "products", None)), 4.0)
        ctx.beat(
            "Halaman Cetak Barcode & Handbook Kasir (Overview)",
            "Halaman Cetak Barcode memudahkan toko menempelkan stiker barcode pada barang curah atau mencetak buku panduan barcode untuk diletakkan di meja kasir.",
            "Halaman Cetak Barcode: susun antrean stiker barcode atau Handbook katalog kasir.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        if hasattr(bp_v, "_add_product_to_queue") and getattr(bp_v, "products", None):
            try:
                bp_v._add_product_to_queue(bp_v.products[0], qty=4)
                ctx.pump(0.35)
            except Exception:
                pass
        bp_left = getattr(bp_v, "notebook", bp_v)
        ctx.beat(
            "Simulasi Tambah Antrean Cetak Stiker Barcode",
            "Tambahkan produk satuan atau pilih sekaligus per kategori dan rak di sisi kiri, lalu tentukan jumlah stiker yang akan dicetak seperti empat stiker dummy ini.",
            "Zoom panel antrean kiri: pilih produk satuan/batch & atur jumlah stiker.",
            target=bp_left, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        bp_right = getattr(bp_v, "paper_canvas", None) or bp_v
        ctx.beat(
            "Pratinjau Tata Letak Label Stiker & Kertas",
            "Di sisi kanan terlihat pratinjau susunan barcode pada kertas stiker label maupun mode Handbook katalog agar barang tanpa kemasan mudah dipindai kasir.",
            "Zoom pratinjau kertas label TSPL / lembar A4 Handbook meja kasir.",
            target=bp_right, zoom=1.45, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Cetak Barcode Selesai",
            "Klik Cetak langsung ke printer barcode thermal atau ekspor lembar PDF siap cetak.",
            "Zoom out penutup: Cetak stiker barcode dan Handbook kasir selesai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_05_jadwal_kerja(ctx):
        close_extra(win)
        win.switch_to_tab("employee_schedule")
        sch_v = win.views.get("employee_schedule")
        pump_until(ctx, lambda: bool(sch_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Jadwal Kerja Karyawan Shift Roster (Overview)",
            "Halaman Jadwal Kerja mengatur pembagian shift Pagi, Siang, Malam, atau Libur per karyawan dalam rentang tanggal tertentu beserta deteksi bentrok jadwal cuti.",
            "Halaman Shift Roster: kelola pembagian jadwal shift mingguan/bulanan tiap karyawan.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(sch_v.tree, 0)
        ctx.beat(
            "Tabel Monitoring Jadwal & Ringkasan Roster",
            "Tabel utama memperlihatkan nama karyawan, hari, kode shift, jam masuk pulang, dan indikator bentrok jadwal jika karyawan sedang cuti.",
            "Zoom tabel roster karyawan lengkap dengan status shift dan jam operasional.",
            target=sch_v.tree, zoom=1.40, click=True, highlight=True, settle=0.45,
        )
        if hasattr(sch_v, "_open_batch_modal"):
            sch_v._open_batch_modal()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            sch_dlg = find_top(win)
            if sch_dlg is not None:
                ctx.beat(
                    "Simulasi Penjadwalan Batch Karyawan per Shift",
                    "Klik Tambah Jadwal Batch, pilih preset jam shift dan rentang tanggal, lalu centang beberapa staf sekaligus untuk menerapkan jadwal dalam satu langkah.",
                    "Zoom form Penjadwalan Batch: pilih cabang, shift preset, tanggal, & centang karyawan.",
                    target=getattr(sch_dlg, "card_container", sch_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Jadwal Kerja Karyawan Selesai",
            "Jadwal roster ini otomatis menjadi acuan ketepatan waktu saat karyawan memindai absensi harian.",
            "Zoom out penutup: jadwal roster shift langsung terintegrasi ke sistem absensi.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_06_cuti_izin_lembur(ctx):
        close_extra(win)
        win.switch_to_tab("employee_leave")
        lv_v = win.views.get("employee_leave")
        pump_until(ctx, lambda: bool(lv_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Pengajuan Cuti, Izin & Lembur (Overview)",
            "Halaman ini memisahkan pengelolaan pengajuan Cuti atau Izin dan Surat Perintah Lembur karyawan lengkap dengan fitur persetujuan supervisor.",
            "Halaman HR Cuti, Izin & Lembur: kelola pengajuan staf, kuota cuti, dan approval.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        if getattr(lv_v, "btn_tab_ot", None) is not None:
            lv_v.btn_tab_ot.invoke()
            ctx.pump(0.45)
        ctx.beat(
            "Berpindah ke Tab Surat Perintah Lembur (SPKL)",
            "Klik tab Lembur untuk meninjau daftar jam lembur staf beserta alasannya dan status persetujuan kepala toko.",
            "Zoom tab Lembur SPKL: pantau jam lembur karyawan yang diajukan.",
            target=lv_v.tree, zoom=1.38, click=True, highlight=True, settle=0.45,
        )
        if getattr(lv_v, "btn_tab_leave", None) is not None:
            lv_v.btn_tab_leave.invoke()
            ctx.pump(0.45)
        if hasattr(lv_v, "_open_create_modal"):
            lv_v._open_create_modal()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            lv_dlg = find_top(win)
            if lv_dlg is not None:
                try:
                    entries_l = [w for w in walk(lv_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if entries_l:
                        entries_l[-1].delete(0, "end")
                        entries_l[-1].insert(0, "Keperluan keluarga akhir pekan (Demo)")
                        ctx.pump(0.25)
                except Exception:
                    pass
                ctx.beat(
                    "Simulasi Form Pengajuan Cuti / Izin Baru",
                    "Pada form pengajuan baru, pilih nama staf, jenis cuti atau izin, rentang tanggal, serta alasan pengajuan seperti contoh dummy ini sebelum dikirim untuk disetujui.",
                    "Zoom form Pengajuan Cuti: isi nama karyawan, jenis izin, tanggal, & alasan.",
                    target=getattr(lv_dlg, "card_container", lv_dlg), zoom=1.42, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Cuti, Izin & Lembur Selesai",
            "Status cuti dan izin yang telah disetujui langsung muncul sebagai keterangan resmi pada laporan kehadiran.",
            "Zoom out penutup: Cuti, Izin, dan Lembur karyawan tercatat rapi dan teraudit.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_07_id_card_karyawan(ctx):
        close_extra(win)
        win.switch_to_tab("employee_id_card")
        id_v = win.views.get("employee_id_card")
        pump_until(ctx, lambda: bool(id_v.tree.get_children()), 4.0)
        _select_first = select_row(id_v.tree, 0)
        try:
            id_v._on_tree_select()
            ctx.pump(0.4)
        except Exception:
            pass
        ctx.beat(
            "Halaman Cetak ID Card Karyawan QR Code (Overview)",
            "Halaman Cetak ID Card merancang kartu tanda pengenal karyawan ukuran standar ISO KTP lengkap dengan logo toko, foto enam kali delapan dari profil pengguna, serta kode QR absensi.",
            "Halaman ID Card Karyawan: pilih staf di kiri & pratinjau kartu berfoto 6x8 + QR di kanan.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        ctx.beat(
            "Pratinjau ID Card Desain Vertikal (Foto 6x8 + QR)",
            "Pilih salah satu karyawan di daftar kiri untuk melihat desain kartu vertikal lengkap dengan nama, jabatan, NIK, foto profil, dan barcode QR unik.",
            "Zoom pratinjau ID Card vertikal: foto 6x8, logo cabang, & QR Code unik absensi.",
            target=getattr(id_v, "preview_card", id_v), zoom=1.68, click=True, highlight=True, settle=0.45,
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
            "Simulasi Ubah Orientasi Horizontal & Cetak Massal",
            "Ubah dropdown orientasi untuk langsung beralih ke desain Horizontal, atau cetak sekaligus beberapa kartu karyawan dalam format lembar A4 siap potong.",
            "Zoom desain Horizontal ID Card beserta dukungan cetak tunggal maupun lembar grid A4.",
            target=getattr(id_v, "preview_card", id_v), zoom=1.68, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Cetak ID Card Selesai",
            "Kartu identitas karyawan langsung dapat dipakai memindai absensi masuk dan pulang setiap hari.",
            "Zoom out penutup: desain kartu vertikal & horizontal siap dicetak.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_03_08_absensi_karyawan(ctx):
        close_extra(win)
        win.switch_to_tab("attendance")
        att_v = win.views.get("attendance")
        pump_until(ctx, lambda: bool(getattr(att_v, "users_data", None)), 4.0)
        ctx.beat(
            "Halaman Absensi Karyawan Scan QR (Overview)",
            "Halaman Absensi mencatat kehadiran karyawan secara real-time cukup dengan memindai QR Code pada ID Card atau mengetik nomor NIK.",
            "Halaman Absensi QR: terminal scan presensi cepat & tabel monitoring kehadiran hari ini.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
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
            "Simulasi Presensi Live dengan Scan QR / NIK",
            "Ketika NIK atau QR ID Card dipindai di kolom F2, kartu umpan balik di kanan langsung mengonfirmasi waktu masuk atau pulang serta status ketepatan waktu terhadap jadwal roster.",
            "Zoom hasil scan presensi dummy: kartu umpan balik menampilkan status hadir real-time.",
            target=scan_box, zoom=1.55, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Tabel Kehadiran Harian & Koreksi Pengawas",
            "Di bagian bawah, seluruh catatan jam masuk, jam pulang, status terlambat, maupun koreksi kehadiran manual tampil rapi untuk diteruskan ke laporan bulanan.",
            "Zoom tabel daftar kehadiran hari ini per karyawan lengkap dengan jadwal shift.",
            target=att_v.tree, zoom=1.40, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Halaman Absensi Karyawan Selesai",
            "Data presensi ini dapat langsung direkapitulasi menjadi laporan absensi periode dari menu Laporan.",
            "Zoom out penutup: sistem absensi QR karyawan berjalan otomatis & akurat.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 4. MENU PEMBELIAN (5 HALAMAN)
    # =========================================================================
    def pg_04_01_pengadaan_terpadu(ctx):
        close_extra(win)
        win.switch_to_tab("procurement")
        ctx.pump(0.75)
        ctx.beat(
            "Pusat Pengadaan & Supply Chain (Overview)",
            "Halaman Pusat Pengadaan menyatukan keempat tahap pembelian barang dalam satu layar tab: Permintaan PR, Purchase Order PO, Penerimaan BPB, dan Retur Supplier.",
            "Pusat Supply Chain: pantau seluruh siklus pengadaan PR → PO → BPB → Retur terpadu.",
            target=None, zoom=1.0, highlight=False, settle=0.55,
        )
        pr_v = win.views.get("procurement")
        bar_tabs = getattr(pr_v, "tab_btn_frame", None) or pr_v
        ctx.beat(
            "Navigasi Antar Tahap Dokumen Pembelian",
            "Gunakan deretan tab di bagian atas untuk berpindah cepat dari permintaan pembelian hingga penerimaan gudang sambil menjaga kesesuaian nomor referensi dokumen.",
            "Zoom tab navigasi pengadaan: alur dokumen terhubung berurutan tanpa input ganda.",
            target=bar_tabs, zoom=1.48, click=True, highlight=True, settle=0.45,
        )
        ctx.beat(
            "Pusat Pengadaan Terpadu Selesai",
            "Anda dapat membuka halaman ini untuk pengelolaan terpadu maupun membuka tiap modul PR, PO, BPB, dan Retur secara langsung dari menu Pembelian.",
            "Zoom out penutup: kontrol penuh siklus pembelian & utang supplier.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_04_02_purchase_request(ctx):
        close_extra(win)
        win.switch_to_tab("procurement_pr")
        pr_v = win.views.get("procurement_pr")
        pump_until(ctx, lambda: bool(pr_v.tree_pr.get_children()), 4.0)
        ctx.beat(
            "Halaman Permintaan Pembelian PR (Overview)",
            "Halaman Purchase Request dipakai tim gudang untuk mengajukan kebutuhan belanja stok barang sebelum diterbitkan Purchase Order resmi ke pemasok.",
            "Halaman PR: ajukan permintaan restok dan pantau status persetujuan Kepala Toko.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(pr_v.tree_pr, 0)
        ctx.beat(
            "Tabel Daftar PR & Status Persetujuan",
            "Pilih dokumen PR pada tabel untuk melihat nilai estimasi pembelian, pemasok tujuan, serta status apakah masih menunggu persetujuan atau telah disetujui.",
            "Zoom tabel PR: periksa nomor pengajuan, estimasi total, & status approval.",
            target=pr_v.tree_pr, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(pr_v, "open_add_pr_dialog"):
            pr_v.open_add_pr_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            pr_dlg = find_top(win)
            if pr_dlg is not None:
                try:
                    entries_p = [w for w in walk(pr_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if entries_p:
                        entries_p[0].delete(0, "end")
                        entries_p[0].insert(0, "Restok mingguan makanan & minuman (Demo)")
                        ctx.pump(0.25)
                except Exception:
                    pass
                ctx.beat(
                    "Simulasi Buat Pengajuan PR Baru Berbasis Rekomendasi",
                    "Saat membuat PR baru, sistem membantu menampilkan rekomendasi kuantitas restok berdasarkan stok minimum toko sehingga pengajuan jauh lebih cepat.",
                    "Zoom form Buat PR baru dengan isi catatan dummy & rekomendasi restok otomatis.",
                    target=getattr(pr_dlg, "card_container", pr_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Purchase Request Selesai",
            "Setelah PR disetujui, daftar barang dapat ditarik langsung menjadi Purchase Order tanpa mengetik ulang.",
            "Zoom out penutup: PR yang disetujui siap diproses menjadi PO resmi.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_04_03_purchase_order(ctx):
        close_extra(win)
        win.switch_to_tab("procurement_po")
        po_v = win.views.get("procurement_po")
        pump_until(ctx, lambda: bool(po_v.tree_po.get_children()), 4.0)
        ctx.beat(
            "Halaman Purchase Order PO Supplier (Overview)",
            "Halaman Purchase Order digunakan untuk menerbitkan surat pemesanan resmi kepada pemasok lengkap dengan harga beli kesepakatan dan termin pembayarannya.",
            "Halaman PO: terbitkan pesanan ke supplier & pantau progres pengiriman barang.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(po_v.tree_po, 0)
        ctx.beat(
            "Pantau Status Order & Cetak Surat PO Resmi",
            "Pada tabel PO, Anda memantau pesanan berstatus Open, diterima sebagian, atau selesai lengkap, serta mencetak surat PO resmi untuk dikirim ke pemasok.",
            "Zoom daftar PO: cek termin bayar Tunai/Tempo, jatuh tempo, & status terima barang.",
            target=po_v.tree_po, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(po_v, "open_add_po_dialog"):
            po_v.open_add_po_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            po_dlg = find_top(win)
            if po_dlg is not None:
                ctx.beat(
                    "Simulasi Form Pembuatan Purchase Order (PO)",
                    "Di jendela buat PO baru, pilih referensi PR yang disetujui untuk menarik rincian barang otomatis, atur termin Tunai atau Tempo, lalu simpan pesanan.",
                    "Zoom form PO baru: tarik item dari PR & tentukan termin tempo pembayaran.",
                    target=getattr(po_dlg, "card_container", po_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Purchase Order Selesai",
            "Nomor PO yang telah terbit siap dicocokkan saat barang tiba di bagian Penerimaan Gudang.",
            "Zoom out penutup: dokumen PO siap ditindaklanjuti saat barang datang di BPB.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_04_04_penerimaan_barang(ctx):
        close_extra(win)
        win.switch_to_tab("procurement_gr")
        gr_v = win.views.get("procurement_gr")
        pump_until(ctx, lambda: bool(gr_v.tree_po_status.get_children() or gr_v.tree_gr.get_children()), 4.0)
        if hasattr(gr_v, "btn_tab_gr") and gr_v.btn_tab_gr is not None:
            gr_v.btn_tab_gr.invoke()
            ctx.pump(0.45)
        ctx.beat(
            "Halaman Penerimaan Barang BPB / LPB (Overview)",
            "Saat pengiriman dari supplier tiba di gudang, catat dokumen Bukti Penerimaan Barang BPB agar stok bertambah, HPP rata-rata terhitung ulang, dan utang usaha tercatat.",
            "Halaman BPB / LPB: verifikasi fisik barang datang, update HPP, & catat utang tempo.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        if gr_v.tree_gr.get_children():
            select_row(gr_v.tree_gr, 0)
            ctx.beat(
                "Daftar Histori Penerimaan Barang & Faktur",
                "Pilih dokumen BPB pada tabel untuk memeriksa nomor Surat Jalan, nilai DPP dan PPN masukan, serta status pembayaran ke pemasok.",
                "Zoom daftar BPB: cocokkan surat jalan pemasok dengan saldo stok yang masuk gudang.",
                target=gr_v.tree_gr, zoom=1.42, click=True, highlight=True, settle=0.45,
            )
        if hasattr(gr_v, "open_add_gr_dialog"):
            gr_v.open_add_gr_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            gr_dlg = find_top(win)
            if gr_dlg is not None:
                try:
                    entries_g = [w for w in walk(gr_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if entries_g:
                        entries_g[0].delete(0, "end")
                        entries_g[0].insert(0, "SJ-INDF-DEMO-2026")
                        ctx.pump(0.25)
                except Exception:
                    pass
                ctx.beat(
                    "Simulasi Input BPB, Surat Jalan, Batch & Kedaluwarsa",
                    "Pada form input BPB, pilih PO asal, ketik nomor Surat Jalan supplier seperti contoh dummy ini, sesuaikan jumlah diterima serta tanggal kedaluwarsa per produk lalu simpan.",
                    "Zoom form input BPB: isi Surat Jalan dummy, jumlah fisik terima, batch, & expired.",
                    target=getattr(gr_dlg, "card_container", gr_dlg), zoom=1.36, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Penerimaan Barang Selesai",
            "Setelah BPB disimpan, barang langsung masuk stok gudang dan siap dipindah ke rak display atau dijual kasir.",
            "Zoom out penutup: stok gudang, rata-rata HPP, & utang AP otomatis terupdate.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_04_05_retur_pembelian(ctx):
        close_extra(win)
        win.switch_to_tab("procurement_return")
        retp_v = win.views.get("procurement_return")
        pump_until(ctx, lambda: bool(retp_v.tree_ret.get_children()), 4.0)
        ctx.beat(
            "Halaman Retur Pembelian ke Supplier (Overview)",
            "Halaman Retur Pembelian digunakan bila ditemukan barang rusak saat bongkar muat atau produk mendekati kedaluwarsa yang perlu dikembalikan ke pemasok.",
            "Halaman Retur Pembelian: kembalikan barang ke pemasok & potong tagihan utang AP.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(retp_v.tree_ret, 0)
        ctx.beat(
            "Audit Histori Retur Pemasok & Potongan Utang",
            "Setiap retur pembelian yang direkam otomatis mengurangi stok gudang sekaligus memotong saldo utang dagang pada pemasok terkait.",
            "Zoom tabel retur pembelian: nomor nota retur, referensi BPB asal, & nilai pengurang utang.",
            target=retp_v.tree_ret, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(retp_v, "open_add_return_dialog"):
            retp_v.open_add_return_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            rp_dlg = find_top(win)
            if rp_dlg is not None:
                ctx.beat(
                    "Simulasi Form Input Retur Pembelian Supplier",
                    "Pada dialog buat retur baru, pilih referensi penerimaan BPB asal, tentukan kuantitas barang yang dikembalikan serta alasan retur sebelum disimpan.",
                    "Zoom form Retur Pembelian: pilih BPB referensi, jumlah retur, & alasan pengembalian.",
                    target=getattr(rp_dlg, "card_container", rp_dlg), zoom=1.38, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Retur Pembelian Selesai",
            "Seluruh siklus pengadaan dari PR, PO, BPB hingga Retur Supplier terintegrasi penuh dengan stok dan akuntansi.",
            "Zoom out penutup: histori retur pembelian tercatat sinkron dengan buku utang.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    # =========================================================================
    # 5. MENU MASTER DATA (7 HALAMAN)
    # =========================================================================
    def pg_05_01_master_produk(ctx):
        close_extra(win)
        win.switch_to_tab("master_products")
        mp_v = win.views.get("master_products")
        pump_until(ctx, lambda: bool(mp_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Produk (Overview)",
            "Master Data Produk mengelola seluruh katalog barang toko: SKU, barcode, kategori, satuan, harga beli modal, harga jual, aturan PPN, dan batas stok minimum.",
            "Halaman Master Produk: kelola katalog barang, filter multi-kriteria, & ekspor/impor Excel.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        if hasattr(mp_v, "ent_search"):
            mp_v.ent_search.delete(0, "end")
            mp_v.ent_search.insert(0, "Bimoli")
            if hasattr(mp_v, "load_data"):
                mp_v.load_data()
                ctx.pump(0.45)
        select_row(mp_v.tree, 0)
        ctx.beat(
            "Simulasi Pencarian Cepat & Tabel Katalog SKU",
            "Ketik kata kunci pencarian seperti Bimoli untuk menyaring ribuan produk secara instan, atau urutkan per kategori, rak, maupun pemasok.",
            "Zoom hasil cari dummy 'Bimoli' pada tabel: SKU, modal HPP, harga jual, & stok total.",
            target=mp_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        if hasattr(mp_v, "ent_search"):
            mp_v.ent_search.delete(0, "end")
            if hasattr(mp_v, "load_data"):
                mp_v.load_data()
                ctx.pump(0.4)
        select_row(mp_v.tree, 0)
        if hasattr(mp_v, "open_edit_product_dialog"):
            mp_v.open_edit_product_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.5)
            mp_dlg = find_top(win)
            if mp_dlg is not None:
                ctx.beat(
                    "Dialog Produk, Kalkulator Margin & Harga Grosir",
                    "Dalam form detail produk, atur harga modal beli, persentase target margin otomatis, status kena PPN, serta harga bertingkat grosir untuk penjualan kuantitas besar.",
                    "Zoom form Edit Produk: atur HPP, target margin otomatis, pajak PPN, & harga grosir.",
                    target=getattr(mp_dlg, "card_container", mp_dlg), zoom=1.35, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Master Produk Selesai",
            "Setiap perubahan harga jual di sini otomatis masuk ke Antrean Price Tag rak agar kasir dan rak selalu kompak.",
            "Zoom out penutup: Master Produk terhubung ke Kasir, Inventori, & Price Tag.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_02_master_kategori(ctx):
        close_extra(win)
        win.switch_to_tab("master_categories")
        cat_v = win.views.get("master_categories")
        pump_until(ctx, lambda: bool(cat_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Kategori (Overview)",
            "Master Kategori mengelompokkan seluruh SKU barang ke dalam kelompok usaha yang rapi untuk memudahkan filter laporan maupun Stock Opname per kategori.",
            "Halaman Master Kategori: klasifikasi kelompok produk agar laporan dan opname rapi.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(cat_v.tree, 0)
        ctx.beat(
            "Daftar Kategori Produk & Jejak Audit",
            "Pilih baris kategori untuk mengedit nama dan deskripsinya. Setiap perubahan kategori dicatat dalam log audit sistem.",
            "Zoom tabel daftar kategori barang lengkap dengan deskripsi & tombol aksi.",
            target=cat_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        add_btn = find_text(cat_v, "Tambah")
        if add_btn is not None:
            try:
                add_btn.invoke()
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                c_dlg = find_top(win)
                if c_dlg is not None:
                    entries_c = [w for w in walk(c_dlg.card_container) if isinstance(w, tk.Entry)]
                    if entries_c:
                        entries_c[0].delete(0, "end")
                        entries_c[0].insert(0, "Makanan Beku (Demo)")
                        ctx.pump(0.25)
                    ctx.beat(
                        "Simulasi Tambah Kategori Produk Baru",
                        "Klik Tambah Kategori lalu isi nama kategori baru seperti contoh dummy ini sebelum disimpan.",
                        "Zoom form Tambah Kategori: ketik nama kategori baru & keterangannya.",
                        target=getattr(c_dlg, "card_container", c_dlg), zoom=1.45, click=True, highlight=True, settle=0.45,
                    )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Master Kategori Selesai",
            "Daftar kategori langsung tersedia sebagai pilihan pada Master Produk, Laporan Penjualan, dan Stock Opname.",
            "Zoom out penutup: Master Data Kategori siap dipakai.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_03_master_satuan(ctx):
        close_extra(win)
        win.switch_to_tab("master_units")
        un_v = win.views.get("master_units")
        pump_until(ctx, lambda: bool(un_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Satuan (Overview)",
            "Master Satuan mendefinisikan kode, nama, serta aturan kuantitas desimal untuk satuan barang standar seperti Pcs, Botol, Bungkus, hingga Kilogram barang timbang.",
            "Halaman Master Satuan: standarisasi satuan ukur & izin qty pecahan desimal.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(un_v.tree, 0)
        ctx.beat(
            "Daftar Satuan & Dukungan Kuantitas Desimal",
            "Satuan khusus seperti Kilogram atau Liter mendukung angka pecahan tiga angka di belakang koma dari gudang hingga transaksi kasir.",
            "Zoom tabel satuan produk: kode simbol unit & status dukungan angka pecahan.",
            target=un_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        add_btn = find_text(un_v, "Tambah")
        if add_btn is not None:
            try:
                add_btn.invoke()
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                u_dlg = find_top(win)
                if u_dlg is not None:
                    entries_u = [w for w in walk(u_dlg.card_container) if isinstance(w, tk.Entry)]
                    if len(entries_u) >= 2:
                        entries_u[0].delete(0, "end")
                        entries_u[0].insert(0, "BOX")
                        entries_u[1].delete(0, "end")
                        entries_u[1].insert(0, "Kotak Kemasan")
                        ctx.pump(0.25)
                    ctx.beat(
                        "Simulasi Tambah Satuan Baru",
                        "Ketik kode singkatan dan nama satuan lengkap pada dialog tambah satuan baru.",
                        "Zoom form Tambah Satuan: isi kode singkat unit & nama lengkapnya.",
                        target=getattr(u_dlg, "card_container", u_dlg), zoom=1.45, click=True, highlight=True, settle=0.45,
                    )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Master Satuan Selesai",
            "Satuan yang terdaftar menjamin konsistensi pencatatan stok dari penerimaan BPB hingga nota penjualan kasir.",
            "Zoom out penutup: Master Data Satuan lengkap dan seragam.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_04_master_rak(ctx):
        close_extra(win)
        win.switch_to_tab("master_racks")
        rk_v = win.views.get("master_racks")
        pump_until(ctx, lambda: bool(rk_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Rak Display & Gudang (Overview)",
            "Master Rak memetakan lokasi rak display di area belanja dan rak penyimpanan gudang belakang beserta lembar Planogram penataan barang.",
            "Halaman Master Rak: kelola kode rak display/gudang, penempatan SKU, & planogram.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(rk_v.tree, 0)
        ctx.beat(
            "Pilih Lokasi Rak & Tombol Isi Produk",
            "Pilih salah satu baris rak lalu klik Lihat Daftar Item atau Cetak Planogram untuk memeriksa susunan SKU dan stok fisik per rak.",
            "Zoom tabel daftar rak & tombol Lihat Daftar Item / Planogram.",
            target=[rk_v.tree, getattr(rk_v, "btn_view_prods", rk_v.tree)], zoom=1.42, click=True, highlight=True, settle=0.45,
        )
        if hasattr(rk_v, "open_view_products_dialog"):
            rk_v.open_view_products_dialog()
            pump_until(ctx, lambda: find_top(win) is not None, 3.0)
            rk_dlg = find_top(win)
            if rk_dlg is not None:
                ctx.beat(
                    "Isi Produk & Saldo Stok pada Rak Terpilih",
                    "Jendela ini memperlihatkan daftar lengkap produk yang ditempatkan pada rak terpilih agar memudahkan pengisian ulang rak display oleh pramuniaga.",
                    "Zoom daftar item & kuantitas stok pada lokasi rak terpilih.",
                    target=getattr(rk_dlg, "card_container", rk_dlg), zoom=1.38, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Master Rak Selesai",
            "Pemisahan rak display dan gudang sangat membantu saat pengisian rak otomatis maupun Stock Opname per rak.",
            "Zoom out penutup: tata letak rak dan planogram terpantau akurat.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_05_master_promosi(ctx):
        close_extra(win)
        win.switch_to_tab("master_promos")
        pv = win.views.get("master_promos")
        pump_until(ctx, lambda: bool(pv.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Promosi & Diskon (Overview)",
            "Halaman Master Promosi mengelola seluruh program diskon toko: potongan harga langsung, beli X gratis Y, serta diskon khusus member berjenjang.",
            "Halaman Master Promosi: atur promo otomatis kasir beserta proteksi harga rugi.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        ctx.beat(
            "Filter Tipe Promosi & Status Aktif",
            "Saring daftar promosi dengan cepat berdasarkan kata kunci nama promo, jenis promosi, maupun status aktif atau terjadwal.",
            "Zoom bilah filter promosi: cari kode/nama, tipe promo seragam, & status.",
            target=[pv.ent_search, pv.cb_filter_type, pv.cb_filter_status], zoom=1.68, highlight=True, settle=0.45,
        )
        pv.open_add_promo_dialog()
        pump_until(ctx, lambda: (find_top(win) is not None and bool(getattr(pv, "products", None))), 4.0)
        p_dlg = find_top(win)
        if p_dlg is not None:
            cards_lf = [w for w in walk(p_dlg.card_container) if isinstance(w, tk.LabelFrame)]
            sim_btn = find_text(p_dlg.bottom_bar, "Simulasi")
            if cards_lf:
                c1 = cards_lf[0]
                c1_entries = [w for w in walk(c1) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                c1_combos = [w for w in walk(c1) if isinstance(w, ttk.Combobox)]
                p_t_bc = tut_ctx.get("promo_buy_barcode", "8992741910015")
                p_r_bc = tut_ctx.get("promo_reward_barcode", "8998866200213")
                p_t_nm = _short_name(tut_ctx.get("promo_buy_name", "Bimoli"))
                p_r_nm = _short_name(tut_ctx.get("promo_reward_name", "Indomie"))
                if len(c1_entries) >= 2:
                    c1_entries[1].delete(0, "end")
                    c1_entries[1].insert(0, f"Beli 1 {p_t_nm} Gratis 1 {p_r_nm}")
                if c1_combos:
                    vals = list(c1_combos[0].cget("values"))
                    if len(vals) >= 2:
                        c1_combos[0].set(vals[1])
                        c1_combos[0].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.2)
                if len(c1_entries) >= 3:
                    c1_entries[2].delete(0, "end")
                    c1_entries[2].insert(0, p_t_bc)
                    c1_entries[2].event_generate("<Return>")
                    ctx.pump(0.4)
                if len(c1_combos) >= 2 and str(c1_combos[1].get()).startswith("--"):
                    match_t = next((v for v in c1_combos[1].cget("values") if p_t_bc in str(v)), None)
                    if match_t:
                        c1_combos[1].set(match_t)
                        c1_combos[1].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.25)
                if len(c1_entries) >= 4:
                    c1_entries[3].delete(0, "end")
                    c1_entries[3].insert(0, p_r_bc)
                    c1_entries[3].event_generate("<Return>")
                    ctx.pump(0.4)
                if len(c1_combos) >= 3 and str(c1_combos[2].get()).startswith("--"):
                    match_r = next((v for v in c1_combos[2].cget("values") if p_r_bc in str(v)), None)
                    if match_r:
                        c1_combos[2].set(match_r)
                        c1_combos[2].event_generate("<<ComboboxSelected>>")
                        ctx.pump(0.25)
                ctx.beat(
                    "Simulasi Input Promo Beli X Gratis Y",
                    f"Isi contoh promo: scan produk target {p_t_nm} dan produk hadiah {p_r_nm} pada dua kolom terpisah sehingga aturan target dan hadiah terpasang persis.",
                    f"Zoom input promo: scan barcode target (**{p_t_nm}**) & hadiah (**{p_r_nm}**) terpisah.",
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
                    "Jalankan Live Simulator Margin & Anti-Rugi",
                    "Klik Simulasi Margin sebelum menyimpan. Simulator menghitung gabungan modal HPP dan potongan promo sehingga pemilik toko memastikan promo tetap aman memberi laba.",
                    "Zoom Live Simulator Margin: pastikan status hijau AMAN di atas HPP modal.",
                    target=sim_target, zoom=1.48, click=True, highlight=True, settle=0.45,
                )
        close_extra(win)
        ctx.beat(
            "Halaman Master Promosi Selesai",
            "Promosi aktif langsung bekerja otomatis di kasir POS tanpa kasir perlu menghitung potongan manual.",
            "Zoom out penutup: promo toko aktif aman dari rugi dan siap berjalan di POS.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_06_master_pelanggan(ctx):
        close_extra(win)
        win.switch_to_tab("master_customers")
        cus_v = win.views.get("master_customers")
        pump_until(ctx, lambda: bool(cus_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Pelanggan Member (Overview)",
            "Master Pelanggan menyimpan data keanggotaan loyalitas toko mulai tingkat Regular, Silver, Gold, hingga Platinum lengkap dengan saldo poin belanja pelanggan.",
            "Halaman Master Pelanggan: kelola member loyalitas, tier diskon, & saldo poin.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(cus_v.tree, 0)
        ctx.beat(
            "Daftar Member, Tier Keanggotaan & Poin Loyalitas",
            "Pilih baris member untuk meninjau riwayat kontak, status tier, batas piutang, maupun penyesuaian poin penukaran saat transaksi kasir.",
            "Zoom tabel pelanggan: kode member, nomor HP, tingkat tier, & saldo poin.",
            target=cus_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        add_btn = find_text(cus_v, "Tambah")
        if add_btn is not None:
            try:
                add_btn.invoke()
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                cu_dlg = find_top(win)
                if cu_dlg is not None:
                    entries_cu = [w for w in walk(cu_dlg.card_container) if isinstance(w, tk.Entry) and not isinstance(w, ttk.Combobox)]
                    if len(entries_cu) >= 2:
                        entries_cu[0].delete(0, "end")
                        entries_cu[0].insert(0, "MBR-DEMO-09")
                        entries_cu[1].delete(0, "end")
                        entries_cu[1].insert(0, "Andi Wijaya (Member)")
                        ctx.pump(0.25)
                    ctx.beat(
                        "Simulasi Pendaftaran Member Baru",
                        "Klik Tambah Pelanggan untuk mendaftarkan anggota baru lengkap dengan kode member, nama, kontak, serta tingkatan keanggotaannya.",
                        "Zoom form pendaftaran pelanggan baru dengan input dummy kode & nama member.",
                        target=getattr(cu_dlg, "card_container", cu_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                    )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Master Pelanggan Selesai",
            "Data pelanggan terhubung ke kasir POS untuk diskon member, perolehan poin, dan catatan piutang.",
            "Zoom out penutup: Master Pelanggan siap menunjang program loyalitas toko.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    def pg_05_07_master_supplier(ctx):
        close_extra(win)
        win.switch_to_tab("master_suppliers")
        sup_v = win.views.get("master_suppliers")
        pump_until(ctx, lambda: bool(sup_v.tree.get_children()), 4.0)
        ctx.beat(
            "Halaman Master Data Supplier & Pemasok (Overview)",
            "Master Supplier mencatat daftar pemasok resmi barang toko beserta kontak penjualan, status PKP pajak PPN, nomor rekening transfer, dan jangka waktu tempo faktur.",
            "Halaman Master Supplier: kelola data pemasok, NPWP/PKP, rekening, & termin bayar.",
            target=None, zoom=1.0, highlight=False, settle=0.5,
        )
        select_row(sup_v.tree, 0)
        ctx.beat(
            "Daftar Supplier, Status PKP & Rekening Pembayaran",
            "Pilih salah satu pemasok pada tabel untuk menyunting informasi rekening pelunasan utang dagang maupun aturan pajak faktur masukannya.",
            "Zoom tabel supplier: kontak pemasok, status PKP PPN, & termin jatuh tempo.",
            target=sup_v.tree, zoom=1.45, click=True, highlight=True, settle=0.45,
        )
        edit_btn = find_text(sup_v, "Edit")
        if edit_btn is not None:
            try:
                edit_btn.invoke()
                pump_until(ctx, lambda: find_top(win) is not None, 3.0)
                sp_dlg = find_top(win)
                if sp_dlg is not None:
                    ctx.beat(
                        "Detail Pemasok, NPWP & Termin Tempo Pembayaran",
                        "Pastikan status Pengusaha Kena Pajak serta hari tempo dicatat akurat di form supplier agar kalkulasi jatuh tempo utang pada saat BPB berjalan otomatis.",
                        "Zoom form detail supplier: NPWP/PKP, rekening transfer, & hari jatuh tempo.",
                        target=getattr(sp_dlg, "card_container", sp_dlg), zoom=1.40, click=True, highlight=True, settle=0.45,
                    )
            except Exception:
                pass
        close_extra(win)
        ctx.beat(
            "Halaman Master Supplier Selesai",
            "Pemasok yang rapi memudahkan seluruh transaksi PR, PO, BPB, dan pelunasan utang AP.",
            "Zoom out penutup: Master Data Supplier terintegrasi ke pembelian & keuangan.",
            target=None, zoom=1.0, highlight=False, settle=0.4, pause_after=0.5,
        )

    return [
        # 1. Aplikasi (3)
        ("01_01_dashboard", "1. Aplikasi", "Halaman Utama / Dashboard Operasional",
         "Pengenalan antarmuka utama TOKOKU POS, header status shift, filter periode KPI, 8 kartu pintasan cepat, & grafik penjualan.", pg_01_01_dashboard),
        ("01_02_mode_siaga", "1. Aplikasi", "Mode Siaga Terminal Kasir [Ctrl+L]",
         "Mengunci layar kasir sementara saat ditinggal tanpa memutus shift aktif dan membuka kunci kembali memakai sandi.", pg_01_02_mode_siaga),
        ("01_03_aktivasi_aplikasi", "1. Aplikasi", "Aktivasi Lisensi Aplikasi",
         "Mengecek kode Hardware ID perangkat kasir, status masa aktif lisensi, serta memuat berkas lisensi resmi.", pg_01_03_aktivasi_aplikasi),
        # 2. Penjualan (4)
        ("02_01_kasir_pos", "2. Penjualan", "Layar Transaksi Kasir POS [F1]",
         "Simulasi penuh kasir POS: scan barcode, promo BOGO otomatis, QRIS dinamis [F8], pembayaran Tunai [F4], checkout [F12], & modal kembalian.", pg_02_01_kasir_pos),
        ("02_02_retur_penjualan", "2. Penjualan", "Retur Penjualan Kasir [F6]",
         "Proses pengembalian barang oleh pembeli mulai mencari nomor struk asal, mencentang item retur, alasan, hingga refund.", pg_02_02_retur_penjualan),
        ("02_03_shift_kasir", "2. Penjualan", "Manajemen Sesi Shift Kasir (Buka, X-Report & Tutup Shift)",
         "Memantau modal awal & estimasi uang laci real-time, mencetak X-Report riwayat shift, serta rekonsiliasi hitung fisik Tutup Shift.", pg_02_03_shift_kasir),
        ("02_04_kas_masuk_keluar", "2. Penjualan", "Kas Masuk & Kas Keluar Laci (BKM / BKK Non-POS)",
         "Mencatat pengeluaran atau pemasukan kas laci di luar penjualan kasir lengkap dengan simulasi dummy hingga cetak slip voucher BKK.", pg_02_04_kas_masuk_keluar),
        # 3. Operasional (8)
        ("03_01_stock_opname_kkso", "3. Operasional", "Stock Opname Fisik (KKSO Full, Kategori, Rak & HP)",
         "Panduan lengkap halaman Stock Opname: memilih cakupan Toko/Rak/Kategori, simulasi input hitung fisik dummy di PC & QR HP, hingga rekonsiliasi selisih.", pg_03_01_stock_opname_kkso),
        ("03_02_rekalkulasi_persediaan", "3. Operasional", "Rekalkulasi & Sinkronisasi Saldo Persediaan",
         "Menjalankan utilitas hitung ulang saldo persediaan rak dan gudang agar 100% sinkron dengan riwayat kartu stok.", pg_03_02_rekalkulasi_persediaan),
        ("03_03_cetak_price_tag", "3. Operasional", "Cetak Price Tag (Label Rak)",
         "Mengelola antrean perubahan harga/promo ke pratinjau kartu Price Tag lengkap dengan promo coret dan barcode rak.", pg_03_03_cetak_price_tag),
        ("03_04_cetak_barcode", "3. Operasional", "Cetak Barcode Produk & Handbook Kasir",
         "Menambahkan produk ke antrean cetak stiker barcode maupun Handbook meja kasir beserta pratinjau ukuran label TSPL/A4.", pg_03_04_cetak_barcode),
        ("03_05_jadwal_kerja", "3. Operasional", "Jadwal Kerja Karyawan [Shift Roster]",
         "Mengelola roster shift Pagi/Siang/Malam karyawan beserta simulasi penjadwalan batch dalam rentang tanggal tertentu.", pg_03_05_jadwal_kerja),
        ("03_06_cuti_izin_lembur", "3. Operasional", "Pengajuan Cuti, Izin & Lembur Karyawan",
         "Mengelola tab pengajuan Cuti/Izin dan Lembur SPKL karyawan, persetujuan pengawas, serta pengisian form pengajuan baru.", pg_03_06_cuti_izin_lembur),
        ("03_07_id_card_karyawan", "3. Operasional", "Cetak ID Card Karyawan [QR Code]",
         "Membuat kartu identitas karyawan standar ISO/KTP berfoto 6x8 dan QR Code absensi dalam desain Vertikal maupun Horizontal.", pg_03_07_id_card_karyawan),
        ("03_08_absensi_karyawan", "3. Operasional", "Absensi Karyawan [Scan QR]",
         "Simulasi presensi real-time karyawan via pemindaian QR Code / NIK beserta verifikasi ketepatan jam shift dan tabel monitoring.", pg_03_08_absensi_karyawan),
        # 4. Pembelian (5)
        ("04_01_pengadaan_terpadu", "4. Pembelian", "Pengadaan & Siklus Pembelian Barang Terpadu",
         "Pengenalan pusat Supply Chain terpadu yang menyatukan siklus Permintaan PR, Order PO, Penerimaan BPB, dan Retur Pemasok.", pg_04_01_pengadaan_terpadu),
        ("04_02_purchase_request", "4. Pembelian", "Pengajuan Permintaan Pembelian (PR)",
         "Memantau daftar permintaan stok PR, status persetujuan, serta simulasi form PR baru berbasis stok minimum toko.", pg_04_02_purchase_request),
        ("04_03_purchase_order", "4. Pembelian", "Purchase Order (PO Supplier Resmi)",
         "Menerbitkan dokumen PO resmi dari PR disetujui, mengatur termin bayar Tempo, dan memantau progres kirim pemasok.", pg_04_03_purchase_order),
        ("04_04_penerimaan_barang", "4. Pembelian", "Penerimaan Barang Supplier (BPB / LPB)",
         "Mencatat penerimaan barang masuk gudang beserta Surat Jalan, nomor batch, kedaluwarsa, HPP rata-rata, dan pencatatan utang.", pg_04_04_penerimaan_barang),
        ("04_05_retur_pembelian", "4. Pembelian", "Retur Pembelian ke Supplier",
         "Memproses pengembalian barang rusak atau kadaluarsa ke pemasok yang otomatis memotong stok gudang dan saldo utang AP.", pg_04_05_retur_pembelian),
        # 5. Master Data (7)
        ("05_01_master_produk", "5. Master Data", "Master Data Produk",
         "Mengelola katalog barang, pencarian cepat SKU/barcode, HPP modal, target margin jual otomatis, aturan PPN, dan harga grosir.", pg_05_01_master_produk),
        ("05_02_master_kategori", "5. Master Data", "Master Data Kategori",
         "Mengelola pengelompokan kategori barang teraudit untuk menyaring katalog katalog, laporan omset, dan Stock Opname kategori.", pg_05_02_master_kategori),
        ("05_03_master_satuan", "5. Master Data", "Master Data Satuan",
         "Mendaftarkan satuan kemasan standar hingga satuan pecahan desimal untuk produk curah atau timbangan.", pg_05_03_master_satuan),
        ("05_04_master_rak", "5. Master Data", "Master Data Rak Display & Gudang",
         "Menata lokasi rak display toko dan gudang beserta pemeriksaan daftar SKU dan lembar planogram per rak.", pg_05_04_master_rak),
        ("05_05_master_promosi", "5. Master Data", "Master Data Promosi & Diskon",
         "Simulasi pembuatan promo Beli X Gratis Y terpisah antara item target dan hadiah beserta pengujian Live Simulator anti-rugi.", pg_05_05_master_promosi),
        ("05_06_master_pelanggan", "5. Master Data", "Master Data Pelanggan",
         "Mengelola daftar pelanggan member Regular hingga Platinum, pendaftaran anggota baru, serta perolehan saldo poin loyalitas.", pg_05_06_master_pelanggan),
        ("05_07_master_supplier", "5. Master Data", "Master Data Supplier",
         "Menyimpan profil lengkap pemasok meliputi kontak, rekening bank pelunasan, status PKP pajak, dan batas tempo faktur.", pg_05_07_master_supplier),
    ]
