import pytest
from datetime import datetime, date, timedelta
from unittest.mock import MagicMock
from sqlalchemy import create_engine
from sqlalchemy.orm import sessionmaker
from sqlalchemy.pool import StaticPool
from app.database import Base
from app.models import (
    User, Role, WarehouseStore, StoreTypeEnum, ShiftLog, ShiftStatusEnum,
    CashMovement, CashMovementEnum, Transaction, TransactionDetail,
    PaymentMethodEnum, Product, AccountsPayable, AccountsReceivable, DebtStatusEnum
)
from app.routers.dashboard_router import get_dashboard_summary


@pytest.fixture
def db_session():
    engine = create_engine("sqlite://", connect_args={"check_same_thread": False}, poolclass=StaticPool)
    Base.metadata.create_all(engine)
    SessionLocal = sessionmaker(bind=engine, autocommit=False, autoflush=False)
    db = SessionLocal()
    try:
        yield db
    finally:
        db.close()
        engine.dispose()


def test_manager_analytics_all_seven_metrics_returned(db_session):
    """
    Memastikan endpoint /api/dashboard/summary menghasilkan 7 metrik manajerial lengkap untuk Role Manager:
    1. KPI Real-time (Omset, Laba Bersih, Rasio Retur)
    2. Peringatan Persediaan Kritis (Total Item, Kritis)
    3. Grafik Tren Per Jam & Jam Sibuk (Peak Hour)
    4. Posisi Kas Laci Aktual (Cash in Drawer: Modal + Tunai - Keluar)
    5. Indikator Pertumbuhan Tekstual (Growth Indicator)
    6. Rincian Non-Tunai (QRIS, EDC Debit, Kredit)
    7. Peringatan Tagihan Supplier (AP) & Piutang Pelanggan (AR) Jatuh Tempo
    """
    # 1. Setup Role Manager & User
    mgr_role = db_session.query(Role).filter(Role.name == "TestManager").first()
    if not mgr_role:
        mgr_role = Role(name="TestManager", description="Manager Role", permissions="*", is_manager=True)
        db_session.add(mgr_role)
        db_session.commit()

    mgr_user = db_session.query(User).filter(User.username == "test_mgr_analytics").first()
    if not mgr_user:
        mgr_user = User(
            username="test_mgr_analytics",
            password_hash="hash",
            full_name="Manager Analitik",
            role_id=mgr_role.id,
            is_active=True
        )
        db_session.add(mgr_user)
        db_session.commit()

    # 2. Setup Toko & Sesi Shift Aktif
    store = db_session.query(WarehouseStore).filter(WarehouseStore.code == "TKMGR").first()
    if not store:
        store = WarehouseStore(code="TKMGR", name="Toko Manager Test", address="Jl. Bisnis 1", type=StoreTypeEnum.STORE)
        db_session.add(store)
        db_session.commit()

    shift = ShiftLog(
        shift_number="SH-MGR-01",
        user_id=mgr_user.id,
        store_id=store.id,
        register_no="POS-01",
        initial_cash_float=500000.0,
        status=ShiftStatusEnum.OPEN
    )
    db_session.add(shift)
    db_session.commit()

    # Cash movement: Pengeluaran operasional Rp 50.000
    mv_out = CashMovement(
        shift_id=shift.id,
        movement_type=CashMovementEnum.EXPENSE,
        amount=50000.0,
        category="Operasional",
        notes="Beli ATK",
        created_by=mgr_user.id
    )
    db_session.add(mv_out)
    db_session.commit()

    # 3. Setup Produk & Transaksi
    prod = Product(
        sku="SKU-MGR-01",
        barcode="899000111222",
        name="Minyak Goreng 2L",
        buy_price=28000.0,
        sell_price=35000.0,
        min_warehouse_stock=10,
        is_active=True
    )
    db_session.add(prod)
    db_session.commit()

    # Transaksi CASH Rp 70.000
    trx_cash = Transaction(
        transaction_no="TRX-MGR-01",
        shift_id=shift.id,
        store_id=store.id,
        user_id=mgr_user.id,
        subtotal=70000.0,
        grand_total=70000.0,
        payment_method=PaymentMethodEnum.CASH,
        pay_amount=100000.0,
        change_amount=30000.0,
        status="COMPLETED",
        created_at=datetime.now()
    )
    db_session.add(trx_cash)
    db_session.commit()

    # Transaksi QRIS Rp 35.000
    trx_qris = Transaction(
        transaction_no="TRX-MGR-02",
        shift_id=shift.id,
        store_id=store.id,
        user_id=mgr_user.id,
        subtotal=35000.0,
        grand_total=35000.0,
        payment_method=PaymentMethodEnum.QRIS,
        pay_amount=35000.0,
        change_amount=0.0,
        status="COMPLETED",
        created_at=datetime.now()
    )
    db_session.add(trx_qris)
    db_session.commit()

    # 4. Setup Supplier & AP & AR Jatuh Tempo Hari Ini
    from app.models import Supplier
    supp = db_session.query(Supplier).filter(Supplier.code == "SUP-MGR-01").first()
    if not supp:
        supp = Supplier(code="SUP-MGR-01", name="PT Distributor Pangan", is_active=True)
        db_session.add(supp)
        db_session.commit()

    today = date.today()
    ap_bill = AccountsPayable(
        payable_no="AP-TEST-001",
        store_id=store.id,
        supplier_id=supp.id,
        due_date=today,
        total_amount=1500000.0,
        paid_amount=0.0,
        remaining_amount=1500000.0,
        status=DebtStatusEnum.UNPAID
    )
    db_session.add(ap_bill)

    ar_bill = AccountsReceivable(
        receivable_no="AR-TEST-001",
        store_id=store.id,
        customer_id=None,
        customer_name="Pelanggan Grosir Budi",
        due_date=today,
        total_amount=450000.0,
        paid_amount=0.0,
        remaining_amount=450000.0,
        status=DebtStatusEnum.UNPAID
    )
    db_session.add(ar_bill)
    db_session.commit()

    # 5. Panggil Endpoint Backend
    res = get_dashboard_summary(store_id=store.id, period="today", current_user=mgr_user, db=db_session)

    # Verifikasi Flag Role Manager
    assert res["is_manager"] is True

    # 1. KPI Real-time
    assert res["today_sales"] >= 105000.0
    assert res["net_profit"] is not None
    assert "return_ratio_pct" in res
    assert res["return_ratio_pct"] is not None

    # 2. Peringatan Persediaan Kritis
    assert res["total_products"] >= 1
    assert "low_stock_count" in res

    # 3. Grafik Tren Per Jam & Jam Sibuk
    assert len(res["hourly_sales"]) == 24
    assert res["peak_hour"] is not None
    assert "hour" in res["peak_hour"]
    assert "sales" in res["peak_hour"]

    # 4. Posisi Kas Laci Aktual (Cash in Drawer: Modal 500rb + Tunai 70rb - Keluar 50rb = 520rb)
    assert res["cash_in_drawer"] is not None
    cid = res["cash_in_drawer"]
    assert cid["initial_cash"] == 500000.0
    assert cid["cash_sales"] >= 70000.0
    assert cid["cash_out"] >= 50000.0
    expected_calc = 500000.0 + cid["cash_sales"] - cid["cash_out"]
    assert cid["expected_cash"] == expected_calc

    # 5. Indikator Pertumbuhan Tekstual
    assert "sales_growth_text" in res

    # 6. Rincian Metode Non-Tunai
    assert res["non_cash_details"] is not None
    assert res["non_cash_details"]["qris"] >= 35000.0
    assert res["non_cash_details"]["total"] >= 35000.0

    # 7. Hutang & Piutang Jatuh Tempo
    assert res["due_alerts"] is not None
    assert res["due_alerts"]["ap_due_count"] >= 1
    assert res["due_alerts"]["ap_due_amount"] >= 1500000.0
    assert res["due_alerts"]["ar_due_count"] >= 1
    assert res["due_alerts"]["ar_due_amount"] >= 450000.0


def test_manager_desktop_gui_cards_layout():
    """
    Memastikan antarmuka Desktop DashboardView me-render 8 kartu KPI & operasional manajerial:
    - Row 0: Omset Penjualan, Laba Bersih, Retur Penjualan, Kas Laci Aktual
    - Row 1: Rincian Non-Tunai, Status Persediaan, Tagihan & Piutang Tempo, Operasional Shift
    - Jam Sibuk / Puncak Transaksi
    """
    import tkinter as tk
    from desktop.views.dashboard_view import DashboardView

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display tidak tersedia di headless test")

    try:
        mock_app = MagicMock()
        mock_app.current_user = {
            "id": 1,
            "username": "admin",
            "role": "Admin",
            "is_manager": True,
            "permissions": ["*"]
        }
        mock_app.has_permission = lambda perm: True

        dash = DashboardView(root, mock_app)
        assert dash._is_manager() is True

        # Periksa keberadaan 8 kartu analitik manajer
        expected_cards = [
            "today_sales", "today_sales_sub", "today_sales_growth",
            "net_profit", "net_profit_sub",
            "today_return", "today_return_sub",
            "cash_in_drawer", "cash_in_drawer_sub",
            "pay_breakdown_title", "pay_breakdown_sub",
            "total_products", "stock_sub",
            "due_alerts_title", "due_alerts_sub",
            "active_shifts", "shift_sub"
        ]
        for key in expected_cards:
            assert key in dash.cards, f"Card key '{key}' harus ada di DashboardView untuk Manager"

        # Periksa canvas grafik per jam & label jam sibuk
        assert dash.chart_canvas is not None
        assert dash.lbl_peak_hour is not None

        # Simulasi update_ui dengan payload analitik
        mock_data = {
            "is_manager": True,
            "server_time": "14:30:00",
            "period_label": "Hari Ini",
            "today_sales": 10000000.0,
            "today_transactions": 50,
            "avg_basket_size": 200000.0,
            "sales_growth_pct": 5.2,
            "sales_growth_text": "▲ Naik 5.2% dari kemarin",
            "net_profit": 2500000.0,
            "net_margin_pct": 25.0,
            "total_cogs": 7000000.0,
            "today_return_amount": 100000.0,
            "today_return_count": 2,
            "return_ratio_pct": 1.0,
            "cash_in_drawer": {
                "initial_cash": 500000.0,
                "cash_sales": 3000000.0,
                "cash_out": 200000.0,
                "expected_cash": 3300000.0
            },
            "today_cash": 3000000.0,
            "today_qris": 4000000.0,
            "today_debit": 2000000.0,
            "today_credit": 1000000.0,
            "total_products": 15222,
            "low_stock_count": 5,
            "due_alerts": {
                "ap_due_count": 3,
                "ap_due_amount": 4500000.0,
                "ar_due_count": 1,
                "ar_due_amount": 350000.0
            },
            "active_shifts": 2,
            "peak_hour": {
                "hour": "17:00",
                "sales": 2450000.0,
                "count": 34
            },
            "hourly_sales": [],
            "category_sales": [],
            "top_selling_products": [
                {
                    "product_id": 1,
                    "name": "Minyak Goreng 2L",
                    "barcode": "899000111222",
                    "category": "Sembako",
                    "total_sold": 20,
                    "revenue": 700000.0,
                    "pct": 7.0
                }
            ],
            "expiring_soon_count": 3,
            "today_void_count": 1,
            "today_void_amount": 35000.0
        }

        # Jalankan callback update UI
        fetch_done_cb = None
        with pytest.MonkeyPatch.context() as mp:
            def mock_run_bg(fetch_fn, on_done=None, on_error=None, root=None):
                nonlocal fetch_done_cb
                fetch_done_cb = on_done
            mp.setattr("desktop.views.dashboard_view.run_in_background", mock_run_bg)
            dash.load_data(force=True)
            if fetch_done_cb:
                fetch_done_cb(mock_data)

        # Verifikasi teks setelah update UI (8 kartu manajer 4x2, format Indonesia & Title Case)
        assert "Rp 10.000.000" in dash.cards["today_sales"].cget("text")
        assert "50 Trx" in dash.cards["today_sales_sub"].cget("text")
        assert "▲ Naik 5,2% dari kemarin" in dash.cards["today_sales_growth"].cget("text")
        assert "Rp 2.500.000" in dash.cards["net_profit"].cget("text")
        assert "Rasio: 1,0%" in dash.cards["today_return_sub"].cget("text")
        assert "Rp 3.300.000" in dash.cards["cash_in_drawer"].cget("text")
        assert "Rp 7.000.000" in dash.cards["pay_breakdown_title"].cget("text")
        assert "15.222 Item" in dash.cards["total_products"].cget("text")
        assert "Kritis: 5" in dash.cards["stock_sub"].cget("text")
        assert "Exp <30hr: 3" in dash.cards["stock_sub"].cget("text")
        assert "2 Shift Aktif" in dash.cards["active_shifts"].cget("text")
        assert "Void: 1 Trx" in dash.cards["shift_sub"].cget("text")
        assert "AP: 3 | AR: 1" in dash.cards["due_alerts_title"].cget("text")
        assert "Hutang: 3" in dash.cards["due_alerts_sub"].cget("text")
        assert "Piutang: 1" in dash.cards["due_alerts_sub"].cget("text")
        assert "17.00" in dash.lbl_peak_hour.cget("text")

        # Verifikasi tabel produk terlaris terisi
        assert dash.tree_top is not None
        top_children = dash.tree_top.get_children()
        assert len(top_children) == 1
        item_vals = [str(v) for v in dash.tree_top.item(top_children[0])["values"]]
        assert "Minyak Goreng 2L" in item_vals

        # Verifikasi adaptasi grafik saat periode week
        dash.current_period = "week"
        mock_data_week = dict(mock_data)
        mock_data_week["daily_trend"] = [
            {"date": "15/11", "full_date": "2026-11-15", "sales": 1000000.0, "count": 10},
            {"date": "16/11", "full_date": "2026-11-16", "sales": 1500000.0, "count": 15},
        ]
        mock_data_week["hourly_sales"] = []
        if fetch_done_cb:
            fetch_done_cb(mock_data_week)
        assert "7 Hari Terakhir" in dash.chart_box.cget("text")

        # Verifikasi event resize canvas tidak memicu NameError ('charts_row')
        mock_event = MagicMock()
        mock_event.width = 600
        dash._on_chart_canvas_resize(mock_event)

    finally:
        root.destroy()


@pytest.mark.parametrize("vw,vh", [(1366, 768), (1920, 1080)])
def test_dashboard_stage1_ui_ux_rules_1366_and_1920(vw, vh):
    """Regresi tahap 1 dashboard pada 1366x768 dan 1920x1080 sesuai ui-ux-rules."""
    import tkinter as tk
    from tkinter import ttk
    from desktop.views.dashboard_view import DashboardView
    from desktop.main_window import MainWindow

    try:
        root = tk.Tk()
        root.withdraw()
    except Exception:
        pytest.skip("Tkinter display tidak tersedia di headless test")

    def _collect(w, cls_type):
        out = [w] if isinstance(w, cls_type) else []
        for c in w.winfo_children():
            out.extend(_collect(c, cls_type))
        return out

    def _assert_no_axis_overlap_or_clip(canvas):
        cw = canvas.winfo_width()
        ch = canvas.winfo_height()
        boxes = []
        for tid in canvas.find_all():
            if canvas.type(tid) == "text":
                b = canvas.bbox(tid)
                assert b is not None
                x0, y0, x1, y1 = b
                assert x0 >= 0 and y0 >= 0 and x1 <= cw and y1 <= ch, (
                    f"Label grafik terpotong: bbox={b} pada kanvas {cw}x{ch}"
                )
                boxes.append(b)
        for i in range(len(boxes)):
            ax0, ay0, ax1, ay1 = boxes[i]
            for j in range(i + 1, len(boxes)):
                bx0, by0, bx1, by1 = boxes[j]
                overlap = (ax0 < bx1 and ax1 > bx0 and ay0 < by1 and ay1 > by0)
                assert not overlap, f"Label sumbu grafik saling menimpa: {boxes[i]} vs {boxes[j]}"

    top = tk.Toplevel(root)
    top.geometry(f"{vw}x{vh}+0+0")
    try:
        mock_app = MagicMock()
        mock_app.current_user = {"id": 1, "username": "admin", "role": "Admin", "is_manager": True, "permissions": ["*"]}
        mock_app.has_permission = lambda perm: True

        dash = DashboardView(top, mock_app)
        dash.pack(fill="both", expand=True)
        top.update()
        top.update_idletasks()

        # 1. Hanya satu scrollbar halaman (tidak ada scrollbar internal di tabel)
        assert len(_collect(dash, ttk.Scrollbar)) == 1

        # 2. Tidak ada 'Segarkan' atau 'Diperbarui' ganda di dalam DashboardView
        all_labels = [str(l.cget("text")) for l in _collect(dash, tk.Label)]
        all_buttons = [str(b.cget("text")) for b in _collect(dash, tk.Button)]
        assert not any("Diperbarui" in t for t in all_labels)
        assert not any("Segarkan" in t for t in all_buttons)

        # 3. Judul seluruh panel tidak terpotong
        for panel in (dash.chart_box, dash.category_box, dash.table_box):
            assert panel.lbl_title.winfo_width() <= panel.winfo_width() + 2
            assert panel.lbl_title.winfo_height() >= panel.lbl_title.winfo_reqheight() - 2

        # 4. Sumbu grafik 24 jam & 30 hari tidak menimpa dan tidak terpotong
        hourly_24 = [{"hour": f"{h:02d}:00", "sales": (h * 450000.0) if h % 3 == 0 else 0.0, "count": h} for h in range(24)]
        dash._draw_hourly_chart(hourly_24)
        top.update()
        _assert_no_axis_overlap_or_clip(dash.chart_canvas)

        daily_30 = [{"date": f"{d:02d}/12", "sales": d * 800000.0, "count": d} for d in range(1, 31)]
        dash._draw_hourly_chart(daily_30)
        top.update()
        _assert_no_axis_overlap_or_clip(dash.chart_canvas)

        # 5. Tabel kosong memakai empty state resmi (tanpa baris palsu, tanpa garis samping, tanpa kalimat ganda)
        empty_payload = {
            "is_manager": True,
            "server_time": "12:02:45",
            "period_label": "Hari Ini",
            "today_sales": 0,
            "today_transactions": 0,
            "low_stock_count": 0,
            "total_products": 10,
            "top_selling_products": [],
            "hourly_sales": hourly_24,
            "category_sales": [],
            "peak_hour": {"hour": "12:02", "sales": 100000, "count": 2},
        }
        cb = None
        with pytest.MonkeyPatch.context() as mp:
            def _run_bg(fetch_fn, on_done=None, on_error=None, root=None):
                nonlocal cb
                cb = on_done
            mp.setattr("desktop.views.dashboard_view.run_in_background", _run_bg)
            dash.load_data(force=True)
            cb(empty_payload)
        top.update()
        ov = dash.tree_top._page_state_overlay
        assert len(dash.tree_top.get_children()) == 0
        assert ov._visible is True
        assert int(ov.card.cget("highlightthickness")) == 0
        assert ov.lbl_subtitle.winfo_manager() == ""

        # --- Verifikasi Tahap 2 ---
        from desktop import styles as st
        import tkinter.font as tkfont

        # 2a. 8 kartu KPI manajer dalam grid 4 kolom x 2 baris (tanpa summary_strip)
        assert len(dash._main_kpi_cards) == 8
        assert dash.summary_strip is None
        coords = {(int(c.grid_info()["row"]), int(c.grid_info()["column"])) for c in dash._main_kpi_cards}
        assert coords == {(r, c) for r in (0, 1) for c in range(4)}

        # 2b. Angka kartu utama 24-32px bold & tanpa garis atas berwarna (height=3)
        kpi_font = tkfont.Font(root=dash, font=dash.cards["today_sales"].cget("font"))
        kpi_px = abs(kpi_font.metrics("linespace"))
        assert kpi_font.cget("weight") == "bold"
        assert 24 <= kpi_px <= 40  # font_px(24, "bold")
        for card in dash._main_kpi_cards:
            assert not any(
                isinstance(ch, tk.Frame) and int(ch.cget("height") or 0) == 3
                for ch in card.winfo_children()
            )
            assert card.winfo_width() >= card.winfo_reqwidth() - 2, f"Kartu terlalu sempit pada {vw}x{vh}"
        assert str(dash.cards["total_products"].cget("fg")).lower() == st.TEXT_PRIMARY.lower()

        # 2c. Tepi kartu pintasan & tombol periode tidak hitam (#6B7280)
        for qcard in dash._quick_action_cards:
            assert str(qcard.cget("highlightbackground")).lower() == st.BORDER_CONTROL.lower()
            assert int(qcard.cget("bd") or 0) == 0
        for p_code, wrap in dash._period_wraps.items():
            expected_col = st.COLOR_PRIMARY if p_code == dash.current_period else st.BORDER_CONTROL
            assert str(wrap.cget("bg")).lower() == expected_col.lower()

        # 2d. Judul Title Case (bukan KAPITAL SEMUA)
        for title_txt in (
            dash.lbl_quick_title.cget("text"),
            dash.lbl_kpi_title.cget("text"),
            dash.chart_box.cget("text"),
            dash.category_box.cget("text"),
            dash.table_box.cget("text"),
        ):
            assert title_txt != title_txt.upper(), f"Judul masih KAPITAL SEMUA: {title_txt}"

        # 2e. Format jam 12.02 (titik) & persentase 0,0% (koma)
        mock_app.set_topbar_sync_time.assert_called_with("12.02 WIB")
        assert "12.02" in dash.lbl_peak_hour.cget("text")
        assert "12:02" not in dash.lbl_peak_hour.cget("text")
        assert "0,0%" in dash.cards["net_profit_sub"].cget("text")
        assert "0.0%" not in dash.cards["net_profit_sub"].cget("text")
        canvas_texts = [dash.chart_canvas.itemcget(tid, "text") for tid in dash.chart_canvas.find_all() if dash.chart_canvas.type(tid) == "text"]
        assert not any(":" in t for t in canvas_texts)

        # 6. Tombol 'Menu Utama' disembunyikan saat di dashboard (termasuk sebelum map) dan tampil di sub-view
        fake_tb = tk.Frame(top)
        fake_lbl = tk.Label(fake_tb, text="")
        fake_lbl.pack(side="left")
        fake_btn = tk.Button(fake_tb, text="⬅ Menu Utama (Dashboard)")
        fake_btn.pack(side="left")
        fake_win = MagicMock()
        fake_win.lbl_current_view_title = fake_lbl
        fake_win.btn_back_home = fake_btn
        MainWindow._configure_topbar_for_tab(fake_win, "dashboard")
        assert fake_btn.winfo_manager() == ""
        MainWindow._configure_topbar_for_tab(fake_win, "master_products")
        assert fake_btn.winfo_manager() == "pack"
    finally:
        top.destroy()
        root.destroy()
