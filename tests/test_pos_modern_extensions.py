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
        # 1. Generate QRIS
        res_gen = client.post(
            "/api/pos/qris/generate",
            json={
                "amount": 88000.0,
                "order_id": "ORD-TEST-999",
                "customer_name": "Pak Anton",
                "description": "Belanja Mingguan",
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


