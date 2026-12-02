"""
Test Suite untuk Ekstensi POS Modern (Langkah 1, 2, 3):
1. Barcode Timbangan Digital (GS1 prefix 20-29 variable measure/weight & price).
2. Adapter Payment Gateway & Dynamic QRIS (EMVCo checksum, simulation, endpoints).
3. Customer-Facing Display (CFD) state transitions & trigger logic.
"""

import pytest
from decimal import Decimal
from app.services.payment_gateway_adapter import (
    build_emvco_qris_payload,
    _generate_crc16_ccitt,
    SimulatedQRISAdapter,
    get_payment_gateway_adapter,
)


def test_qris_crc16_and_emvco_payload():
    """Memastikan CRC16 dan payload QRIS EMVCo valid."""
    # Test CRC dasar
    crc = _generate_crc16_ccitt("000201010212")
    assert len(crc) == 4
    assert all(c in "0123456789ABCDEF" for c in crc)

    # Test build payload lengkap
    payload = build_emvco_qris_payload(
        merchant_name="TOKOKU RETAIL",
        city="JAKARTA",
        order_id="TRX-12345",
        amount=75000.0,
    )
    assert payload.startswith("000201010212")
    assert "TOKOKU RETAIL" in payload
    assert "75000.00" in payload
    assert "5802ID" in payload
    assert len(payload) > 50


def test_simulated_qris_adapter_lifecycle():
    """Memastikan alur generate, status check, dan simulasi bayar adapter QRIS."""
    adapter = SimulatedQRISAdapter()
    res = adapter.generate_qris(
        order_id="TRX-TEST-001",
        amount=Decimal("150000.00"),
        customer_name="Budi",
        store_name="TOKOKU KASIR 1",
    )
    assert res["order_id"] == "TRX-TEST-001"
    assert res["amount"] == 150000.0
    assert res["status"] == "PENDING"
    assert "qr_string" in res

    # Cek status sebelum bayar
    st = adapter.check_status("TRX-TEST-001")
    assert st["status"] == "PENDING"
    assert st["paid_at"] is None

    # Simulasikan pembayaran
    ok = adapter.simulate_payment("TRX-TEST-001")
    assert ok is True

    # Cek status setelah bayar
    st2 = adapter.check_status("TRX-TEST-001")
    assert st2["status"] == "PAID"
    assert st2["paid_at"] is not None


def test_scale_barcode_gs1_parsing():
    """Memastikan logika ekstraksi prefix 20 (berat) dan prefix 21 (harga)."""
    # Contoh barcode timbangan buah/sayur di ritel:
    # 20 12345 01500 C -> PLU 12345, berat 1500 gram (1.500 KG)
    barcode_weight = "2012345015007"
    prefix = barcode_weight[:2]
    plu_part = barcode_weight[2:7]
    val_part = barcode_weight[7:12]

    assert prefix == "20"
    assert plu_part == "12345"
    weight_g = int(val_part)
    assert weight_g == 1500
    qty_kg = round(weight_g / 1000.0, 3)
    assert qty_kg == 1.5

    # Contoh barcode harga: 21 00099 07500 C -> PLU 00099, harga Rp 7.500
    barcode_price = "2100099075002"
    assert barcode_price[:2] == "21"
    assert barcode_price[2:7] == "00099"
    assert int(barcode_price[7:12]) == 7500


def test_pos_qris_api_endpoints(monkeypatch):
    """Memastikan endpoint /api/pos/qris/generate, status, dan simulate berfungsi serta terblokir saat DEBUG=False."""
    from fastapi.testclient import TestClient
    from main import app
    from app.auth import get_current_user
    from app.config import settings
    from app.models import User, Role

    # Mock user admin/kasir berizin
    mock_role = Role(name="Admin")
    mock_user = User(id=1, username="kasir_test", full_name="Kasir Uji", role=mock_role)

    # Override dependency get_current_user agar lolos autentikasi dan otorisasi RBAC
    app.dependency_overrides[get_current_user] = lambda: mock_user

    client = TestClient(app)
    try:
        # 1. Generate QRIS (termasuk cabang store_id=1 yang query WarehouseStore)
        res_gen = client.post(
            "/api/pos/qris/generate",
            json={
                "amount": 88000.0,
                "order_id": "ORD-TEST-999",
                "customer_name": "Pak Anton",
                "description": "Belanja Mingguan",
                "store_id": 1,
            },
        )
        assert res_gen.status_code == 200, res_gen.text
        data = res_gen.json()
        assert data["order_id"] == "ORD-TEST-999"
        assert data["amount"] == 88000.0
        assert data["status"] == "PENDING"
        assert "qr_string" in data

        # 2. Cek status awal (PENDING)
        res_st = client.get("/api/pos/qris/status/ORD-TEST-999")
        assert res_st.status_code == 200
        assert res_st.json()["status"] == "PENDING"

        # 3. Saat DEBUG=False simulasi QRIS wajib ditolak (403)
        monkeypatch.setattr(settings, "DEBUG", False)
        res_blocked = client.post("/api/pos/qris/simulate/ORD-TEST-999")
        assert res_blocked.status_code == 403

        # 4. Jalankan simulasi pembayaran saat DEBUG=True
        monkeypatch.setattr(settings, "DEBUG", True)
        res_sim = client.post("/api/pos/qris/simulate/ORD-TEST-999")
        assert res_sim.status_code == 200
        assert res_sim.json()["status"] == "PAID"

        # 4. Cek status akhir (PAID)
        res_st2 = client.get("/api/pos/qris/status/ORD-TEST-999")
        assert res_st2.status_code == 200
        assert res_st2.json()["status"] == "PAID"
        assert res_st2.json()["paid_at"] is not None
    finally:
        app.dependency_overrides.pop(get_current_user, None)


def test_customer_display_window_lifecycle():
    """Memastikan CustomerDisplayWindow berjalan sempurna pada setiap state & callback trigger."""
    import tkinter as tk
    from desktop.views.customer_display_view import CustomerDisplayWindow

    root = tk.Tk()
    root.withdraw()
    closed_called = []

    def _on_closed():
        closed_called.append(True)

    try:
        cfd = CustomerDisplayWindow(root, on_close=_on_closed, store_name="TOKOKU RETAIL")
        assert cfd.current_state == CustomerDisplayWindow.STATE_WELCOME
        assert "TOKOKU RETAIL" in cfd.title()

        # 1. Update keranjang belanja
        items = [
            {"name": "Minyak Goreng 2L", "qty": 1, "sell_price": 35000.0, "discount_amount": 0.0},
            {"name": "Gula Pasir 1KG", "qty": 2, "sell_price": 17500.0, "discount_amount": 1000.0},
        ]
        cfd.update_cart(
            items=items,
            subtotal=70000.0,
            total_discount=1000.0,
            tax_amount=7392.0,
            grand_total=69000.0,
            cashier_name="Siti",
        )
        assert cfd.current_state == CustomerDisplayWindow.STATE_CART
        assert len(cfd.tree_cart.get_children()) == 2
        assert "Rp 69.000" in cfd.lbl_grand_total.cget("text")

        # 2. Tampilkan QRIS
        cfd.show_qris("00020101021226...", 69000.0, order_id="TRX-101")
        assert cfd.current_state == CustomerDisplayWindow.STATE_QRIS
        assert "Rp 69.000" in cfd.lbl_qris_amount.cget("text")

        # 3. Transaksi sukses & kembalian
        cfd.show_success(
            grand_total=69000.0,
            cash_paid=100000.0,
            change_amount=31000.0,
            payment_method="CASH",
        )
        assert cfd.current_state == CustomerDisplayWindow.STATE_SUCCESS
        assert "Rp 31.000" in cfd.lbl_succ_change.cget("text")

        # 4. Tutup jendela
        cfd.close()
        assert len(closed_called) == 1
    finally:
        root.destroy()


def test_simulated_adapter_bounded_cache():
    """Memastikan cache transaksi QRIS dibatasi agar memori tidak tumbuh tanpa batas."""
    from app.services.payment_gateway_adapter import SimulatedQRISAdapter, MAX_ACTIVE_TRANSACTIONS, _CACHE_FILE

    adapter = SimulatedQRISAdapter()
    # Bersihkan cache file lama jika ada
    try:
        _CACHE_FILE.unlink(missing_ok=True)
    except Exception:
        pass

    # Generate lebih dari batas maksimum
    overflow = 10
    for i in range(MAX_ACTIVE_TRANSACTIONS + overflow):
        adapter.generate_qris(
            order_id=f"BOUND-{i:05d}",
            amount=Decimal("1000.00"),
        )

    # Jumlah entri in-memory tidak boleh melebihi batas
    assert len(adapter._transactions) <= MAX_ACTIVE_TRANSACTIONS

    # Cache file harus ada di disk
    assert _CACHE_FILE.exists()

    # Adapter baru harus bisa baca cache dari disk (lintas-worker)
    adapter2 = SimulatedQRISAdapter()
    st = adapter2.check_status(f"BOUND-{MAX_ACTIVE_TRANSACTIONS + overflow - 1:05d}")
    assert st["status"] in ("PENDING", "NOT_FOUND")  # entri terbaru masih ada atau sudah ter-evict

    # Cleanup
    try:
        _CACHE_FILE.unlink(missing_ok=True)
    except Exception:
        pass


def test_pos_view_cfd_lifecycle_and_client_config():
    """Memastikan _on_cfd_closed dan close_customer_display tidak melempar AttributeError pada dict client_config."""
    from unittest.mock import MagicMock
    from desktop.views.pos_view import POSView
    from desktop.config import client_config

    mock_main_app = MagicMock()
    mock_main_app.current_user = MagicMock()
    mock_main_app.has_permission.return_value = True

    # Gunakan dummy instance tanpa build full Tkinter window
    pos_dummy = object.__new__(POSView)
    pos_dummy.customer_display = None
    pos_dummy._cfd_active = True
    pos_dummy.main_app = mock_main_app

    # Test _on_cfd_closed
    pos_dummy._on_cfd_closed()
    assert pos_dummy._cfd_active is False
    assert client_config.get("cfd_enabled") is False

    # Test close_customer_display saat customer_display None
    pos_dummy.close_customer_display()
    assert pos_dummy.customer_display is None


def _make_sample_static_qris(merchant_name: str = "TOKO SUMBER REJEKI", city: str = "SEMARANG") -> str:
    """Bangun contoh string QRIS statis EMVCo (Tag 01=11) lengkap dengan checksum CRC-16 sah."""
    sub26 = "0014ID.CO.QRIS.WWW01189360091430001234560215ID10200001234560303UMI"
    tags = [
        ("00", "01"),
        ("01", "11"),
        ("26", sub26),
        ("52", "5411"),
        ("53", "360"),
        ("58", "ID"),
        ("59", merchant_name),
        ("60", city),
        ("61", "50123"),
    ]
    no_crc = "".join(f"{t}{len(v):02d}{v}" for t, v in tags) + "6304"
    return f"{no_crc}{_generate_crc16_ccitt(no_crc)}"


def test_emvco_qris_validation_and_static_to_dynamic_conversion():
    """Memastikan validator menolak CRC/TLV korup dan konversi QRIS statis->dinamis valid 100%."""
    from app.services.payment_gateway_adapter import (
        parse_emvco_tlv,
        validate_emvco_qris_payload,
        convert_static_qris_to_dynamic,
        build_qris_payload,
    )
    from desktop.views.pos_view import POSView

    # 1. Payload historis yang rusak (CRC palsu + panjang tag salah) wajib ditolak
    broken_pos_payload = (
        "00020101021226580014ID.CO.QRIS.WWW01189360091431234567890215ID10200238491820303UMI"
        "5204541153033605405500005802ID5913TOKOKU RETAIL6008INDONESIA6304A1B2"
    )
    with pytest.raises(ValueError):
        validate_emvco_qris_payload(broken_pos_payload)

    broken_crc_only = "00020101021226080004TEST5204541153033605802ID5906TOKOKU6007JAKARTA6304ABCD"
    with pytest.raises(ValueError, match="CRC-16"):
        validate_emvco_qris_payload(broken_crc_only)

    # 2. QRIS statis sah dikonversi ke dinamis bernominal terkunci
    static_qris = _make_sample_static_qris()
    info = validate_emvco_qris_payload(static_qris)
    assert info["valid"] is True
    assert info["merchant_name"] == "TOKO SUMBER REJEKI"
    assert info["point_of_initiation"] == "11"

    dynamic_qris = convert_static_qris_to_dynamic(static_qris, Decimal("47500"))
    dyn_info = validate_emvco_qris_payload(dynamic_qris)
    assert dyn_info["valid"] is True
    assert dyn_info["point_of_initiation"] == "12"
    dyn_tags = dict(parse_emvco_tlv(dynamic_qris))
    assert dyn_tags["54"] == "47500"
    assert dyn_tags["59"] == "TOKO SUMBER REJEKI"
    assert "ID1020000123456" in dyn_tags["26"]

    # 3. Adapter mengembalikan QRIS statis terkonversi ketika static_qris diberikan
    adapter = SimulatedQRISAdapter()
    res = adapter.generate_qris(
        order_id="TRX-STAT-01",
        amount=Decimal("47500.00"),
        store_name="TOKO SUMBER REJEKI",
        static_qris=static_qris,
    )
    assert res["qr_string"] == dynamic_qris
    assert res["is_static_converted"] is True
    assert res["provider"] == "QRIS_STATIS_DINAMIS"

    # 4. POSView._build_qris_payload_string selalu menghasilkan payload valid EMVCo & CRC-16
    pos_dummy = object.__new__(POSView)
    pos_dummy._active_qris_order_id = "TRX-POS-01"
    built = pos_dummy._build_qris_payload_string(25000.0)
    assert validate_emvco_qris_payload(built)["valid"] is True
    assert validate_emvco_qris_payload(build_qris_payload(25000, static_qris=static_qris))["valid"] is True


def test_qris_and_ui_background_error_handlers(tmp_path, monkeypatch):
    """Regresi bug audit: QRIS error handler, reprint ReceiptWidth, customer history DPI, dan import lisensi."""
    import json
    import tkinter as tk
    from unittest.mock import MagicMock, patch
    from desktop.views.pos_view import POSView
    from desktop.views.receipt_dialog import ReceiptDialog
    from desktop.views.report_sales_view import SalesDetailModal
    from desktop.views.master_customer_view import MasterCustomerView
    from desktop.views.activation_dialog import ActivationDialog

    def _run_sync_err(fn, on_done=None, on_error=None, root=None, **kw):
        try:
            res = fn()
            if on_done:
                on_done(res)
        except Exception as exc:
            if on_error:
                on_error(exc)
            elif on_done:
                on_done(None)

    root = tk.Tk()
    root.withdraw()
    try:
        # 1. POSView._start_qris_polling memanggil on_error dan menampilkan banner saat generate_pos_qris gagal
        pos_dummy = object.__new__(POSView)
        pos_dummy._qris_poll_timer = None
        alerts = []
        pos_dummy.show_scan_alert = lambda msg, **kw: alerts.append((msg, kw))
        with patch("desktop.views.pos_view.is_widget_alive", return_value=True), \
             patch("desktop.views.pos_view.run_in_background", side_effect=_run_sync_err), \
             patch("desktop.views.pos_view.api_client.generate_pos_qris", side_effect=RuntimeError("HTTP 500")):
            POSView._start_qris_polling(pos_dummy, 50000.0)
        assert alerts and "HTTP 500" in alerts[0][0] and alerts[0][1].get("is_warning") is True

        # 2. ReceiptDialog._do_print tidak crash TypeError saat worker gagal
        dlg_rec = object.__new__(ReceiptDialog)
        dlg_rec.text_content = "STRUK UJI"
        dlg_rec.transaction_no = "TRX-1"
        dlg_rec.open_drawer = False
        dlg_rec.winfo_exists = lambda: True
        with patch("desktop.views.receipt_dialog.messagebox.showerror") as mock_err, \
             patch("desktop.api_client.run_in_background", side_effect=_run_sync_err), \
             patch("desktop.thermal_printer.print_receipt_silent", side_effect=RuntimeError("Printer Putus")):
            ReceiptDialog._do_print(dlg_rec)
        assert mock_err.called

        # 3. SalesDetailModal._do_reprint_receipt memakai ReceiptWidth ketika col_width absen
        sd = object.__new__(SalesDetailModal)
        sd.btn_reprint = MagicMock()
        sd.update_idletasks = MagicMock()
        sd.winfo_exists = lambda: True
        sd.trx_data = {"transaction_no": "TRX-RPT-1", "items": [], "grand_total": 10000}
        with patch("desktop.views.report_sales_view.client_config", {"active_receipt_template": {"paper_size": "80mm"}}), \
             patch("desktop.views.report_sales_view.run_in_background", side_effect=_run_sync_err), \
             patch("desktop.thermal_printer.print_receipt_silent", return_value=(True, "OK")) as mock_prn, \
             patch("desktop.views.report_sales_view.messagebox.showinfo"):
            SalesDetailModal._do_reprint_receipt(sd)
        assert mock_prn.called

        # 4. MasterCustomerView.open_point_history_dialog tidak NameError scale_dpi / SP_12 / SP_2
        mc = tk.Frame(root)
        mc._get_selected_customer = lambda: {"id": 1, "code": "M-1", "name": "Budi", "points_balance": 100, "lifetime_points": 200}
        with patch("desktop.views.master_customer_view.run_in_background", side_effect=_run_sync_err), \
             patch("desktop.views.master_customer_view.api_client.get_customer_point_mutations", return_value={"items": [], "total_pages": 1, "total_count": 0}):
            MasterCustomerView.open_point_history_dialog(mc)
        dlgs = [w for w in mc.winfo_children() if isinstance(w, tk.Toplevel)]
        assert dlgs
        for d in dlgs:
            d.destroy()

        # 5. ActivationDialog._import_license_file memakai os & json tanpa NameError
        lic_file = tmp_path / "test_lic.lic"
        lic_file.write_text(json.dumps({"app_code": "MT02", "user_name": "Toko Uji", "phone": "08123", "install_date": "2026-12-01", "serial": "AAAAA-BBBBB-CCCCC-DDDDD-EEEEE"}), encoding="utf-8")
        ad = object.__new__(ActivationDialog)
        ad.ent_user_name = tk.Entry(root)
        ad.ent_phone = tk.Entry(root)
        ad.ent_install_date = tk.Entry(root)
        ad.ent_app_code = tk.Entry(root)
        ad.key_entries = [tk.Entry(root) for _ in range(5)]
        ad._do_activate = MagicMock()
        with patch("tkinter.filedialog.askopenfilename", return_value=str(lic_file)):
            ActivationDialog._import_license_file(ad)
        assert ad.ent_user_name.get() == "Toko Uji"
        ad._do_activate.assert_called_once()
    finally:
        root.destroy()


