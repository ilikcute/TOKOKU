import pytest
import tkinter as tk
from unittest.mock import MagicMock, patch

from desktop.views.telegram_config_dialog import TelegramConfigDialog
from desktop.telegram_notifier import (
    send_shift_open_notification,
    send_shift_close_notification,
    send_eod_notification,
    send_eom_notification,
    send_goods_receipt_notification,
    send_purchase_return_notification,
    send_sales_return_notification,
    send_sale_notification,
    send_activation_notification,
    send_low_stock_notification,
    send_restore_notification,
    DEFAULT_RECIPIENTS
)

def test_telegram_config_dialog_instantiation():
    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError as e:
        pytest.skip(f"Tkinter environment not available: {e}")
    try:
        dlg = TelegramConfigDialog(root)
        assert dlg.winfo_exists()
        assert dlg.ent_bot_token.get() != ""
        assert len(dlg.tree.get_children()) >= 1
        
        # Test 11 variables exist and are booleans
        assert dlg.var_shift_open.get() is True
        assert dlg.var_shift_close.get() is True
        assert dlg.var_sales.get() is True
        assert dlg.var_sales_ret.get() is True
        assert dlg.var_gr.get() is True
        assert dlg.var_purchase_ret.get() is True
        assert dlg.var_stock.get() is True
        assert dlg.var_eod.get() is True
        assert dlg.var_eom.get() is True
        assert dlg.var_act.get() is True
        assert dlg.var_backup_restore.get() is True

        # Test selecting/deselecting all
        dlg._set_all_checkboxes(False)
        assert dlg.var_shift_open.get() is False
        assert dlg.var_eom.get() is False
        assert dlg.var_backup_restore.get() is False

        dlg._set_all_checkboxes(True)
        assert dlg.var_shift_open.get() is True
        assert dlg.var_eom.get() is True
        assert dlg.var_backup_restore.get() is True

        # Test selecting recipient
        dlg._reset_to_new_recipient()
        assert dlg.selected_recipient is None
        assert dlg.ent_chat_id.get() == ""
        dlg.destroy()
    finally:
        root.destroy()

def test_telegram_notification_helpers():
    with patch("desktop.telegram_notifier.send_telegram_broadcast") as mock_broadcast:
        # 1. Shift Open
        send_shift_open_notification("TOKOKU TEST", "1", "POS-01", "Budi", 100000.0)
        assert mock_broadcast.called
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "BUKA SESI SHIFT KASIR BARU" in msg
        assert "Budi" in msg
        assert cat == "notify_shift_open"

        # 2. Shift Close
        send_shift_close_notification(
            "TOKOKU TEST", "1", "POS-01", "Budi",
            "08:00", "16:00", 25, 1500000.0,
            1600000.0, 1600000.0, 0.0,
            1000000.0, 300000.0, 200000.0
        )
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "TUTUP SESI SHIFT KASIR (X-REPORT)" in msg
        assert "1,500,000" in msg or "1.500.000" in msg
        assert cat == "notify_shift_close"

        # 3. EOD
        send_eod_notification("TOKOKU TEST", "CLS-20260827-01", "2026-08-27", "Admin", 5000000.0, 80, 2, 3000000.0, 2000000.0)
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "LAPORAN TUTUP HARI / EOD (Z-REPORT)" in msg
        assert "CLS-20260827-01" in msg
        assert cat == "notify_eod"

        # 4. EOM
        send_eom_notification("TOKOKU TEST", "EOM-2026-08", "2026-08", "Admin", 150000000.0, 2400, 45000000.0, 30, 60)
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "LAPORAN TUTUP BUKU BULANAN (EOM)" in msg
        assert "2026-08" in msg
        assert cat == "notify_eom"

        # 5. Goods Receipt (BPB)
        send_goods_receipt_notification(
            "TOKOKU TEST", "BPB-20260827-001", "PO-001", "SJ-9988", "PT INDOFOOD", "Staff A",
            [{"name": "Indomie Goreng", "qty": 10, "unit": "DUS", "subtotal": 1200000.0}], 1200000.0
        )
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "PENERIMAAN BARANG SUPPLIER (BPB / LPB)" in msg
        assert "PT INDOFOOD" in msg
        assert "Indomie Goreng" in msg
        assert cat == "notify_goods_receipt"

        # 6. Purchase Return
        send_purchase_return_notification(
            "TOKOKU TEST", "RET-20260827-001", "BPB-20260827-001", "PT INDOFOOD", "Staff A", "Barang Rusak",
            [{"name": "Indomie Goreng", "qty": 2, "unit": "DUS", "subtotal": 240000.0}], 240000.0
        )
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "RETUR PEMBELIAN KE SUPPLIER" in msg
        assert "Barang Rusak" in msg
        assert cat == "notify_purchase_return"

        # 7. Sales Return
        send_sales_return_notification(
            "TOKOKU TEST", "RET-POS-001", "TRX-20260827-001", "Pak Joko", "Kasir 1", "Salah Beli Varian",
            [{"name": "Susu UHT 1L", "qty": 1, "unit": "PCS", "subtotal": 18000.0}], 18000.0
        )
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "RETUR PENJUALAN KONSUMEN (REFUND)" in msg
        assert "Pak Joko" in msg
        assert "Salah Beli Varian" in msg
        assert cat == "notify_sales_return"

        # 8. Restore Database Notification
        send_restore_notification(
            status="SUCCESS",
            target_file="tokoku_mysql_20260928_120000.sql",
            db_type="MYSQL",
            restored_by="Administrator",
            tables_count=32,
            products_count=150,
            users_count=5,
            safety_backup_file="backups/pre_restore_safety/safety.sql"
        )
        msg, cat = mock_broadcast.call_args[0][0], mock_broadcast.call_args[1]["filter_category"]
        assert "RESTORE DATABASE BERHASIL LENGKAP" in msg
        assert "tokoku_mysql_20260928_120000.sql" in msg
        assert "32" in msg
        assert cat == "notify_backup_restore"
