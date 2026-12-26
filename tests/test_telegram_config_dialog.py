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

def test_telegram_config_dialog_instantiation(_tg_root_tk):
    if not _tg_root_tk:
        pytest.skip("Tkinter environment not available")
    root = _tg_root_tk
    dlg = TelegramConfigDialog(root)
    try:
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

        # Verify interactive bot & OTP pairing widgets are mounted cleanly offline
        assert hasattr(dlg, "var_bot_interactive")
        assert dlg.var_bot_interactive.get() is True
        assert hasattr(dlg, "cmb_pair_user")
        assert hasattr(dlg, "var_pair_hpp")
        assert hasattr(dlg, "bindings_tree")
        assert hasattr(dlg, "lbl_otp_code")

        # Verify rendering active and revoked bindings without get_zebra_tag TypeError
        dlg._render_bindings_table([
            {"id": 1, "user_full_name": "Owner", "store_name": "Pusat", "effective_bot_role": "OWNER", "can_view_hpp": True, "chat_id": 1001, "is_active": True, "last_active_at": "2026-12-02"},
            {"id": 2, "user_full_name": "Mgr", "store_name": "Cabang", "effective_bot_role": "MANAGER", "can_view_hpp": False, "chat_id": 1002, "is_active": False, "last_active_at": None},
        ])
        assert len(dlg.bindings_tree.get_children()) == 2
        assert "danger" in dlg.bindings_tree.item("2", "tags")

        # Test secondary-station save when server_has_token=True without local token
        dlg._server_has_token = True
        dlg.ent_bot_token.delete(0, "end")
        dlg.ent_bot_token.insert(0, "YOUR_TELEGRAM_BOT_TOKEN_HERE")
        mock_api = MagicMock()
        mock_api.token = "tok-jwt"
        mock_api.save_telegram_bot_config.return_value = {"poller_running": False, "has_token": True}
        def _sync_bg(fn, on_done=None, on_error=None, **kw):
            try:
                res = fn()
                if on_done:
                    on_done(res)
            except Exception as exc:
                if on_error:
                    on_error(exc)

        with patch("desktop.views.telegram_config_dialog.run_in_background", side_effect=_sync_bg), \
             patch("desktop.views.telegram_config_dialog.api_client", mock_api), \
             patch("desktop.views.telegram_config_dialog.save_client_config", return_value=True), \
             patch("tkinter.messagebox.showinfo"):
            dlg._do_save_all()
        assert mock_api.save_telegram_bot_config.called
        assert mock_api.save_telegram_bot_config.call_args[1]["bot_token"] is None
    finally:
        if dlg.winfo_exists():
            dlg.close_modal()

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


def test_telegram_config_dialog_preserves_enabled_on_first_setup_and_warns_otp():
    class _Var:
        def __init__(self, val):
            self.val = val
        def get(self):
            return self.val
        def set(self, val):
            self.val = val

    class _Lbl:
        def __init__(self, text=""):
            self.cfg = {"text": text, "fg": ""}
        def config(self, **kw):
            self.cfg.update(kw)
        def cget(self, key):
            return self.cfg[key]

    class _Entry:
        def __init__(self, text="YOUR_TELEGRAM_BOT_TOKEN_HERE"):
            self._text = text
        def get(self):
            return self._text

    class _Cmb:
        def __init__(self):
            self._vals = []
        def __setitem__(self, key, value):
            if key == "values":
                self._vals = value
        def current(self, idx):
            pass

    dlg = TelegramConfigDialog.__new__(TelegramConfigDialog)
    dlg.winfo_exists = lambda: True
    dlg.var_bot_interactive = _Var(True)
    dlg.ent_bot_token = _Entry()
    dlg.lbl_bot_name = _Lbl()
    dlg.lbl_poller_status = _Lbl()
    dlg.cmb_pair_user = _Cmb()
    dlg.var_pair_user = _Var("1 - Owner (Admin | Pusat)")
    dlg.var_pair_hpp = _Var(True)
    dlg.btn_gen_otp = _Lbl()
    dlg.lbl_otp_code = _Lbl()
    dlg.lbl_otp_info = _Lbl()
    dlg._eligible_users = []
    dlg._last_otp_code = ""
    dlg._server_has_token = False
    dlg._server_poller_running = False
    dlg._render_bindings_table = lambda _rows: None

    mock_api = MagicMock()
    mock_api.token = "tok-jwt"
    mock_api.get_telegram_bot_config.return_value = {
        "has_token": False,
        "is_enabled": False,
        "poller_running": False,
        "eligible_users": [{"id": 1, "full_name": "Owner", "role_name": "Admin", "store_name": "Pusat"}],
    }
    mock_api.get_telegram_bindings.return_value = []
    mock_api.generate_telegram_pair_code.return_value = {
        "code": "123456",
        "expires_at": "2026-12-02 14:00:00",
    }

    def _sync_bg(fn, on_done=None, on_error=None, **kwargs):
        res = fn()
        if on_done:
            on_done(res)

    with patch("desktop.views.telegram_config_dialog.api_client", mock_api), \
         patch("desktop.views.telegram_config_dialog.run_in_background", side_effect=_sync_bg):
        dlg._refresh_interactive_data()
        # First-time setup (has_token=False) harus mempertahankan centang Aktifkan Bot Interaktif
        assert dlg.var_bot_interactive.get() is True

        # Generate OTP saat bot server NONAKTIF harus memunculkan peringatan
        dlg._generate_pairing_otp()
        assert dlg.lbl_otp_code.cget("text") == "123456"
        assert "PERINGATAN" in dlg.lbl_otp_info.cget("text")


@pytest.fixture(scope="module")
def _tg_root_tk():
    try:
        r = tk.Tk()
        r.withdraw()
        yield r
        r.destroy()
    except tk.TclError:
        yield None


def test_telegram_config_dialog_ui_tokens_static_audit():
    """Audit statis: nol hex literal, nol tuple font literal, nol LabelFrame, nol relief='solid', nol helper lama, nol emoji."""
    import ast
    import re
    from pathlib import Path

    src = Path("desktop/views/telegram_config_dialog.py").read_text(encoding="utf-8")

    assert re.search(r"#[0-9a-fA-F]{3,8}\b", src) is None, "Ditemukan warna hex literal"
    assert "LabelFrame" not in src, "Ditemukan LabelFrame"
    assert re.search(r'relief\s*=\s*["\']solid["\']', src) is None, "Ditemukan relief='solid'"
    for banned in (
        "create_btn_add",
        "create_btn_save",
        "create_btn_secondary",
        "create_btn_outline",
        "create_btn_delete",
    ):
        assert banned not in src, f"Helper tombol lama masih dipakai: {banned}"
    assert not any(ord(ch) > 0x2600 for ch in src), "Ditemukan karakter emoji"

    tree = ast.parse(src)
    for node in ast.walk(tree):
        if isinstance(node, ast.keyword) and node.arg == "font":
            assert not isinstance(node.value, ast.Tuple), f"Literal font tuple di baris {node.lineno}"


def test_telegram_config_dialog_open_and_save_without_changes_preserves_data(_tg_root_tk):
    """Membuka TelegramConfigDialog lalu Simpan tanpa perubahan tidak mengubah penerima maupun config bot."""
    if not _tg_root_tk:
        pytest.skip("Tkinter environment not available")

    import copy

    initial_recipients = [
        {
            "id": 1,
            "chat_id": "123456789",
            "name": "Owner Toko",
            "username": "@owner_tokoku",
            "is_developer": False,
            "notify_shift_open": True,
            "notify_shift_close": True,
            "notify_sales": True,
            "notify_sales_return": True,
            "notify_goods_receipt": True,
            "notify_purchase_return": True,
            "notify_low_stock": True,
            "notify_eod": True,
            "notify_eom": True,
            "notify_activation": True,
            "notify_backup_restore": True,
            "is_active": True,
        }
    ]
    expected_recipients = copy.deepcopy(initial_recipients)
    saved_payloads = []
    mock_api = MagicMock()
    mock_api.token = "tok-jwt"
    mock_api.get_telegram_bot_config.return_value = {
        "has_token": True,
        "is_enabled": True,
        "poller_running": False,
        "eligible_users": [],
    }
    mock_api.get_telegram_bindings.return_value = []
    mock_api.save_telegram_bot_config.return_value = {"has_token": True, "poller_running": False}

    def _sync_bg(fn, on_done=None, on_error=None, **_kw):
        try:
            res = fn()
            if on_done:
                on_done(res)
        except Exception as exc:
            if on_error:
                on_error(exc)

    def _fake_save(cfg):
        saved_payloads.append(copy.deepcopy(cfg.get("telegram_recipients")))
        return True

    with patch("desktop.views.telegram_config_dialog.get_telegram_recipients", return_value=copy.deepcopy(initial_recipients)), \
         patch("desktop.views.telegram_config_dialog.get_active_bot_token", return_value="123456:ABCDEF_valid_token_sample"), \
         patch("desktop.views.telegram_config_dialog.api_client", mock_api), \
         patch("desktop.views.telegram_config_dialog.run_in_background", side_effect=_sync_bg), \
         patch("desktop.views.telegram_config_dialog.save_client_config", side_effect=_fake_save), \
         patch("desktop.views.telegram_config_dialog.has_encryption_key", return_value=False), \
         patch("tkinter.messagebox.showinfo"):
        dlg = TelegramConfigDialog(_tg_root_tk)
        dlg._do_save_all()

    assert saved_payloads == [expected_recipients]
    mock_api.save_telegram_bot_config.assert_called_once_with(
        bot_token="123456:ABCDEF_valid_token_sample",
        is_enabled=True,
    )


def test_telegram_config_dialog_ui_ux_matrix_resolutions_and_dpi(_tg_root_tk):
    """Verifikasi runtime TelegramConfigDialog pada 1366x768 & 1920x1080 skala 100% & 125%."""
    if not _tg_root_tk:
        pytest.skip("Tkinter environment not available")

    from tkinter import ttk
    import desktop.styles as _styles
    from desktop.styles import BG_MODAL_CANVAS, BORDER_CONTROL, FONT_SIZE_BODY, MODAL_MAX_HEIGHT_RATIO
    from desktop.views.button_helper import UIButton
    from desktop.views.modal_helper import ModalCardFrame

    paginator_nav = {"«", "◀", "▶", "»"}

    def _walk(w):
        yield w
        for c in w.winfo_children():
            yield from _walk(c)

    scenarios = [
        (1366, 768, 1.0),
        (1366, 768, 1.25),
        (1920, 1080, 1.0),
        (1920, 1080, 1.25),
    ]

    for sw, sh, dpi in scenarios:
        orig_dpi = _styles.DPI_SCALE
        _styles.DPI_SCALE = dpi
        try:
            with patch("desktop.views.telegram_config_dialog._get_monitor_for_window", return_value=(0, 0, sw, sh)), \
                 patch.object(tk.Misc, "winfo_screenwidth", return_value=sw), \
                 patch.object(tk.Misc, "winfo_screenheight", return_value=sh), \
                 patch("desktop.views.telegram_config_dialog.api_client") as mock_api, \
                 patch("desktop.views.telegram_config_dialog.run_in_background"):
                mock_api.token = "tok-jwt"
                dlg = TelegramConfigDialog(_tg_root_tk)
                try:
                    dlg.update_idletasks()
                    dlg.update()

                    assert getattr(dlg, "header_frame", None) is None
                    assert isinstance(dlg.card, ModalCardFrame)
                    all_widgets = list(_walk(dlg))
                    assert not any(isinstance(w, tk.LabelFrame) for w in all_widgets)

                    max_h = int(sh * MODAL_MAX_HEIGHT_RATIO)
                    assert dlg.winfo_height() <= max_h + 2, (
                        f"({sw}x{sh} @{dpi}) tinggi {dlg.winfo_height()} > 90% ({max_h})"
                    )

                    # Footer terlihat & urutan Batal (kiri) < Simpan (kanan)
                    dlg_bottom = dlg.winfo_rooty() + dlg.winfo_height()
                    assert dlg.btn_cancel.winfo_rootx() < dlg.btn_save_all.winfo_rootx()
                    for b in (dlg.btn_cancel, dlg.btn_save_all):
                        assert b.winfo_rooty() + b.winfo_height() <= dlg_bottom + 2

                    # Satu primary button di seluruh dialog
                    ui_buttons = [w for w in all_widgets if isinstance(w, UIButton) and w.cget("text") not in paginator_nav]
                    primaries = [b for b in ui_buttons if b.variant_name == "primary"]
                    assert len(primaries) == 1 and primaries[0] is dlg.btn_save_all

                    # Semua secondary button non-paginator memakai _border_frame BORDER_CONTROL
                    for b in ui_buttons:
                        if b.variant_name == "secondary":
                            assert getattr(b, "_border_frame", None) is not None, f"Tombol '{b.cget('text')}' tanpa _border_frame"
                            assert str(b._border_color).lower() == BORDER_CONTROL.lower()

                    # Entry memakai _border_wrap & font -14px
                    expected_px = f"-{round(FONT_SIZE_BODY * dpi)}"
                    for ent in [w for w in all_widgets if type(w) is tk.Entry]:
                        assert hasattr(ent, "_border_wrap")
                        assert expected_px in str(ent.cget("font")), f"Font Entry tidak sesuai {expected_px}: {ent.cget('font')}"

                    # Combobox readonly tanpa sorotan seleksi
                    for cb in [w for w in all_widgets if isinstance(w, ttk.Combobox)]:
                        assert str(cb.cget("state")) == "readonly"
                        assert not cb.selection_present()

                    # Checkbutton berlatar BG_MODAL_CANVAS
                    st = ttk.Style(dlg)
                    assert st.lookup("Telegram.TCheckbutton", "background").lower() == BG_MODAL_CANVAS.lower()

                    # Panel kanan notebook mengisi >= 85% tinggi card_container
                    assert dlg.nb_right.winfo_height() >= int(dlg.card_container.winfo_height() * 0.85)
                finally:
                    dlg.close_modal()
        finally:
            _styles.DPI_SCALE = orig_dpi
