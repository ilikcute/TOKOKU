"""Regresi terarah untuk memverifikasi seluruh perbaikan 18 temuan audit keamanan & keandalan."""

import asyncio
import csv
import os
import pathlib
from types import SimpleNamespace
from unittest.mock import MagicMock, patch

import pytest


# ---------------------------------------------------------------------------
# #1 & #6: Generator Lisensi & Skrip Setup Server
# ---------------------------------------------------------------------------
def test_license_bundle_does_not_ship_dev_config():
    spec_text = pathlib.Path("license_tools/license_key_generator.spec").read_text(encoding="utf-8")
    assert "datas_list = []" in spec_text

    build_text = pathlib.Path("tools/build_all_distributions.py").read_text(encoding="utf-8")
    assert '".dev_config.json"' in build_text

    import license_tools.license_key_generator as lkg

    candidates = lkg.get_config_candidates()
    assert str(lkg.BUNDLE_DIR) not in {os.path.dirname(c) for c in candidates if os.path.dirname(c) != lkg.APP_DIR}

    gen_src = pathlib.Path("license_tools/license_key_generator.py").read_text(encoding="utf-8")
    assert "PIN Default Developer: 2026" not in gen_src
    assert 'app_code="MT02"' not in gen_src


def test_init_mysql_batch_uses_temp_env_not_inline_python_interpolation():
    bat_text = pathlib.Path("tools/INISIALISASI_DATABASE_MYSQL.bat").read_text(encoding="utf-8")
    assert "TOKOKU_DB_PASS" in bat_text
    assert "os.environ.get('TOKOKU_DB_PASS'" in bat_text
    assert "password='%DB_PASS%'" not in bat_text


def test_server_installer_wizard_fails_loudly_on_password_randomize_error(tmp_path):
    from tools import server_installer_wizard as siw

    errors = []
    successes = []

    class _Var:
        def __init__(self, v):
            self.v = v

        def get(self):
            return self.v

        def set(self, v):
            self.v = v

    stub = SimpleNamespace(
        source_dir=None,
        var_install_dir=_Var(str(tmp_path / "srv")),
        var_db_host=_Var("localhost"),
        var_db_port=_Var("3306"),
        var_db_user=_Var("root"),
        var_db_pass=_Var(""),
        var_db_name=_Var("pos_inventory_db"),
        var_store_name=_Var("Toko Uji"),
        var_init_db=_Var(True),
        var_admin_pass=_Var(""),
        var_status=_Var(""),
        var_create_desktop=_Var(False),
        var_open_firewall=_Var(False),
        use_existing_database=False,
        after=lambda _ms, fn: fn(),
        _on_install_success=lambda: successes.append(True),
        _on_install_error=lambda msg: errors.append(msg),
    )

    with patch.object(siw, "init_mysql_database", return_value=39), \
         patch.object(siw, "randomize_default_user_passwords", side_effect=RuntimeError("DB timeout")), \
         patch.object(siw.subprocess, "run"):
        siw.ServerInstallerWizard._run_install_thread(stub)

    assert successes == []
    assert len(errors) == 1
    assert "Gagal mengamankan password akun bawaan" in errors[0]


# ---------------------------------------------------------------------------
# #5: Keamanan Restore SQL & Sidecar Checksum
# ---------------------------------------------------------------------------
@pytest.mark.parametrize(
    "payload",
    [
        "-- MySQL dump\nSELECT 'ok'\nINTO OUTFILE 'C:/evil.txt';\n",
        "-- MySQL dump\n/*!50001 CREATE USER 'evil'@'%' IDENTIFIED BY 'pw' */;\n",
        "-- MySQL dump\n\\! calc.exe\n",
        "-- MySQL dump\nDROP DATABASE\nmysql;\n",
    ],
)
def test_scan_sql_dump_safety_blocks_multiline_and_cli_escapes(tmp_path, payload):
    from tools.backup_db import _scan_sql_dump_safety

    dump = tmp_path / "malicious.sql"
    dump.write_text(payload, encoding="utf-8")
    with pytest.raises(ValueError, match="DITOLAK"):
        _scan_sql_dump_safety(str(dump))


def test_restore_rejects_missing_checksum_sidecar(tmp_path):
    from tools.backup_db import run_database_restore

    dump = tmp_path / "valid_but_no_sha.sql"
    dump.write_text("-- MySQL dump\nCREATE TABLE t1 (id INT);\n", encoding="utf-8")
    with pytest.raises(ValueError, match="checksum"):
        run_database_restore(str(dump), verify_checksum=True)


# ---------------------------------------------------------------------------
# #2, #11, #12, #16: Sync Offline POINT, AP Decimal, Idempotency, Image & Size Cap
# ---------------------------------------------------------------------------
def test_sync_rejects_offline_point_payments():
    from app.sync_service import _reject_offline_point_payment

    with pytest.raises(ValueError, match="Poin Member"):
        _reject_offline_point_payment("TRX-1", "POINT", [])

    with pytest.raises(ValueError, match="Poin Member"):
        _reject_offline_point_payment(
            "TRX-2",
            "SPLIT",
            [{"payment_method": "CASH", "amount": 5000}, {"payment_method": "POINT", "amount": 1000}],
        )

    assert _reject_offline_point_payment("TRX-3", "cash", [{"payment_method": "CASH", "amount": 5000}]) == "CASH"


def test_validate_raster_image_blocks_svg_and_scripts():
    from fastapi import HTTPException
    from app.auth import validate_raster_image_data_uri

    png_uri = "data:image/png;base64,iVBORw0KGgo="
    assert validate_raster_image_data_uri(png_uri) == png_uri

    for bad in ("data:image/svg+xml;base64,PHN2Zz4=", "javascript:alert(1)"):
        with pytest.raises(HTTPException) as exc:
            validate_raster_image_data_uri(bad)
        assert exc.value.status_code == 400


def test_decode_code_from_base64_image_enforces_size_cap():
    from fastapi import HTTPException
    from app.routers.inventory_router import (
        ImageDecodePayload,
        MAX_DECODE_IMAGE_BASE64_CHARS,
        decode_code_from_base64_image,
        decode_opname_barcode_image,
    )

    oversized = "A" * (MAX_DECODE_IMAGE_BASE64_CHARS + 1)
    assert decode_code_from_base64_image(oversized) is None

    fake_db = MagicMock()
    fake_db.query.return_value.filter.return_value.first.return_value = SimpleNamespace(id=1, store_id=1)
    with patch("app.routers.inventory_router.authenticate_opname_session_access"):
        with pytest.raises(HTTPException) as exc:
            decode_opname_barcode_image(
                session_id=1,
                payload=ImageDecodePayload(image_base64=oversized),
                x_opname_token="tok",
                current_user=None,
                db=fake_db,
            )
    assert exc.value.status_code == 413


# ---------------------------------------------------------------------------
# #9: Sanitasi CSV / Excel Formula Injection (CWE-1236)
# ---------------------------------------------------------------------------
def test_sanitize_excel_row_and_csv_delimiter(tmp_path):
    from desktop.export_helper import export_records_to_csv, sanitize_excel_row

    row = sanitize_excel_row([1, "=CMD()", "+evil", "-evil", "@SUM(A1)", "\t=1", "-1500.50", "+25", 99.5, "Normal"])
    assert row == [1, "'=CMD()", "'+evil", "'-evil", "'@SUM(A1)", "'\t=1", "-1500.50", "+25", 99.5, "Normal"]

    out_csv = tmp_path / "produk.csv"
    export_records_to_csv(str(out_csv), ["No", "Nama"], [[1, "=1+1"]], delimiter=",")
    with open(out_csv, "r", encoding="utf-8-sig", newline="") as f:
        parsed = list(csv.reader(f, delimiter=","))
    assert parsed == [["No", "Nama"], ["1", "'=1+1"]]


# ---------------------------------------------------------------------------
# #10: ESC/POS Control Byte Strip, Receipt HTML Logo Guard, Telegram Router Errors
# ---------------------------------------------------------------------------
def test_clean_escpos_text_and_receipt_logo_xss_guard():
    from desktop.thermal_printer import clean_escpos_text
    from desktop.receipt_formatter import ReceiptFormatter

    cleaned = clean_escpos_text("Promo\x1b\x70\x00Test\r\nOK\x1dV\x00")
    assert "\x1b" not in cleaned
    assert "\x1d" not in cleaned
    assert "\x00" not in cleaned
    assert "\r" not in cleaned
    assert "\n" not in cleaned

    base_data = {"store_name": "Toko <Uji>", "transaction_no": "T-1", "items": [], "grand_total": 1000}

    html_svg = ReceiptFormatter.format_sale_receipt_html(
        {**base_data, "store_logo": "data:image/svg+xml;base64,PHN2Zz4="},
        template={"show_logo": True},
    )
    assert "<img" not in html_svg

    html_attr = ReceiptFormatter.format_sale_receipt_html(
        {**base_data, "store_logo": "x' onerror='alert(1)"},
        template={"show_logo": True},
    )
    assert "<img" not in html_attr

    html_png = ReceiptFormatter.format_sale_receipt_html(
        {**base_data, "store_logo": "data:image/png;base64,iVBORw0KGgo="},
        template={"show_logo": True},
    )
    assert "<img src='data:image/png;base64,iVBORw0KGgo='" in html_png


def test_telegram_router_masks_internal_exception_details():
    from app.services.telegram.router import TelegramRouter
    from app.services.telegram.auth import TelegramUserContext

    fake_auth = MagicMock()
    fake_auth.check_rate_limit.return_value = (True, None)
    fake_auth.resolve_user = MagicMock()
    user = TelegramUserContext(chat_id=101, user_id=1, username="u", role="OWNER", allowed_stores=None)

    async def _resolve(_cid):
        return user

    async def _audit(*_args, **_kwargs):
        return None

    fake_auth.resolve_user = _resolve
    fake_auth.record_audit = _audit

    sent_msgs = []
    cb_answers = []

    class _FakeBot:
        async def send_message(self, chat_id, text, **_kw):
            sent_msgs.append((chat_id, text))

        async def answer_callback_query(self, cq_id, text=None, show_alert=False):
            cb_answers.append((cq_id, text, show_alert))

    router = TelegramRouter(fake_auth)

    async def _cmd_boom(_u, _args, _bot):
        raise RuntimeError("SELECT password_hash FROM users WHERE secret='abc'")

    async def _cb_valerr(_u, _data, _meta, _bot):
        raise ValueError("Tanggal <2026> tidak valid")

    router.register_command("boom", _cmd_boom)
    router.register_callback("bad", _cb_valerr)

    bot = _FakeBot()
    asyncio.run(router.dispatch_update({"message": {"chat": {"id": 101}, "text": "/boom"}}, bot))
    asyncio.run(
        router.dispatch_update(
            {"callback_query": {"id": "cq1", "data": "bad:x:y:1", "message": {"chat": {"id": 101}, "message_id": 1}}},
            bot,
        )
    )

    assert len(sent_msgs) == 1
    assert "password_hash" not in sent_msgs[0][1]
    assert "Terjadi kesalahan internal" in sent_msgs[0][1]
    assert "Tanggal <2026> tidak valid" in cb_answers[0][1]


# ---------------------------------------------------------------------------
# #13: Integrity Checker Telegram Escaping & Scheduler HH:MM Normalization
# ---------------------------------------------------------------------------
def test_scheduler_normalizes_invalid_hhmm_and_shares_builder():
    from tools.windows_task_scheduler import build_schtasks_command, register_integrity_scheduled_task

    bad = build_schtasks_command(time_str="25:99", frequency="UNKNOWN", run_level="BAD")
    assert bad["time"] == "23:00"
    assert bad["frequency"] == "DAILY"
    assert bad["run_level"] == "LIMITED"

    captured_cmds = []

    def _fake_run(cmd, **_kw):
        captured_cmds.append(cmd)
        return SimpleNamespace(returncode=0, stdout="OK", stderr="")

    with patch("tools.windows_task_scheduler.subprocess.run", side_effect=_fake_run), \
         patch("tools.windows_task_scheduler.get_scheduler_status", return_value={"exists": True}):
        res = register_integrity_scheduled_task(time_str="99:99", notify=True)
        assert res["status"] == "SUCCESS"
        assert "06:30" in captured_cmds[0]
        assert any("--notify" in part for part in captured_cmds[0])


def test_integrity_checker_escapes_html_and_checks_recipients(tmp_path):
    from tools import integrity_checker as ic

    fake_conn = MagicMock()
    fake_conn.get_server_info.return_value = "8.0"
    anomalies = ([{"code": "INV-001", "name": "Stok <minus>&err", "severity": "HIGH", "count": 3, "count_baru": 1}], "ANOMALI")

    sent = []

    def _fake_send(message, chat_id=None, token=None, parse_mode="HTML"):
        sent.append((chat_id, token, message))
        return True, "OK"

    with patch.object(ic, "REPORT_DIR", str(tmp_path)), \
         patch.object(ic, "STATE_FILE", str(tmp_path / "state.json")), \
         patch.object(ic, "get_connection", return_value=fake_conn), \
         patch.object(ic, "run_checks", return_value=anomalies), \
         patch("desktop.telegram_notifier.get_active_bot_token", return_value="123456:ValidToken"), \
         patch("desktop.telegram_notifier.get_telegram_recipients", return_value=[
             {"chat_id": "777001", "is_active": True, "notify_backup_restore": True},
             {"chat_id": "777002", "is_active": False, "notify_backup_restore": True},
         ]), \
         patch("desktop.telegram_notifier.send_telegram_msg", side_effect=_fake_send):
        rc = ic.run_integrity_check(notify=True, print_table=False)

    assert rc == 2
    assert len(sent) == 1
    assert sent[0][0] == "777001"


# ---------------------------------------------------------------------------
# #15 & #14 & #18: Config Lock, Secrets Path, Store Cache, RBAC/Tax Pagination
# ---------------------------------------------------------------------------
def test_secrets_path_and_config_lock_and_store_cache(tmp_path, monkeypatch):
    from desktop import secrets_store, config
    from desktop.api_client import APIClient

    assert os.path.isabs(secrets_store.SECRETS_FILE)

    tmp_cfg = tmp_path / "station_config.json"
    monkeypatch.setattr(config, "CONFIG_FILE", str(tmp_cfg))
    monkeypatch.setattr(config, "client_config", {"station_id": "POS-01", "store_id": 1})
    assert config.update_client_config({"store_id": 2, "store_name": "Cabang 2"}) is True
    assert tmp_cfg.exists()
    assert config.client_config["store_id"] == 2

    client = APIClient("http://localhost:8000")
    client._cache.set("stores", [{"id": 1}])
    client._cache.set("stores_all", [{"id": 1}, {"id": 2, "is_active": False}])
    with patch.object(client, "request", return_value={"id": 3}):
        client.create_store({"name": "Baru"})
    assert "stores" not in client._cache
    assert "stores_all" not in client._cache

    client.switch_to_offline_mode("http://127.0.0.1:8000")
    assert client.is_offline_mode is True
    client.switch_to_online_mode()
    assert client.is_offline_mode is False


def test_rbac_dialog_and_tax_recap_paginate_large_datasets():
    import tkinter as tk
    from desktop.views.rbac_dialog import RBACDialog
    from desktop.views.report_tax_recap_view import ReportTaxRecapView

    try:
        root = tk.Tk()
        root.withdraw()
    except tk.TclError:
        pytest.skip("Tkinter display unavailable")

    try:
        big_users = [
            {"id": i, "username": f"usr{i}", "full_name": f"User {i}", "role_name": "Cashier", "store_name": "Semua Cabang", "is_active": True}
            for i in range(1, 66)
        ]
        with patch("desktop.views.rbac_dialog.api_client") as mock_api, \
             patch("desktop.views.rbac_dialog.run_in_background"):
            mock_api.get_available_permissions.return_value = []
            mock_api.get_roles.return_value = []
            mock_api.get_stores.return_value = []
            mock_api.get_users.return_value = big_users

            dlg = RBACDialog(root)
            dlg.users = big_users
            dlg._render_users_table()
            assert len(dlg.tree_users.get_children()) == 50
            dlg.destroy()

        tax_view = ReportTaxRecapView(root, current_user={"role": "Admin"})
        tax_view.tax_details = {
            "input_tax_invoices": [{"receipt_no": f"GR-{i}", "dpp": 1000, "tax_percent": 11.0, "tax_amount": 110, "grand_total": 1110} for i in range(40)],
            "sales_returns": [{"return_no": f"SR-{i}", "total_refund": 1110, "tax_amount": 110} for i in range(35)],
            "purchase_returns": [],
        }
        tax_view._render_tab_masukan()
        tax_view._render_tab_retur()
        assert len(tax_view.tree_masukan.get_children()) == 25
        assert len(tax_view.tree_retur.get_children()) == 25
        tax_view.destroy()
        root.update_idletasks()
    finally:
        root.destroy()


def test_shortcut_scanner_does_not_assume_pos_ready():
    from desktop.main_window import MainWindow

    called = []

    class DummyWin:
        active_view_key = "dashboard"
        current_user = {"username": "kasir"}
        views = {}

        def switch_to_tab(self, key):
            called.append(key)

    DummyWin._shortcut_scanner = MainWindow._shortcut_scanner
    w = DummyWin()
    w._shortcut_scanner()
    assert called == ["pos"]
