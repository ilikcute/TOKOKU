from __future__ import annotations

import asyncio
from datetime import timedelta
from io import BytesIO
import json
import os
from unittest.mock import AsyncMock, patch

from fastapi.testclient import TestClient
from openpyxl import load_workbook
import pytest

from app.auth import get_password_hash
from app.database import SessionLocal
from app.models import (
    Category,
    Product,
    ProductStock,
    Role,
    ShiftLog,
    ShiftStatusEnum,
    TelegramAuditLog,
    TelegramBinding,
    TelegramBotConfig,
    TelegramPairingCode,
    Transaction,
    TransactionDetail,
    PaymentMethodEnum,
    User,
    WarehouseStore,
)
from app.services.telegram.adapter import (
    TelegramAuditRepository,
    TelegramBindingRepository,
    TelegramPairingService,
    TelegramReportAdapter,
    decrypt_bot_token,
    encrypt_bot_token,
    mask_bot_token,
)
from app.services.telegram.auth import TelegramAuthService, TelegramUserContext
from app.services.telegram.exporter import build_excel_bytes, parse_export_date_range
from app.services.telegram.handlers.common import build_main_menu_keyboard, build_period_keyboard
from app.services.telegram.manager import build_telegram_router, should_start_telegram_poller
from app.services.telegram.poller import TelegramPollerWorker, _redact_token
from app.services.telegram.router import TelegramBotClient
from app.utils.timezone import get_now_wib_naive
from main import app


class _DummyBot:
    def __init__(self) -> None:
        self.messages: list[tuple[int, str, dict | None]] = []
        self.edits: list[tuple[int, int, str, dict | None]] = []
        self.callbacks: list[tuple[str, str | None, bool]] = []
        self.actions: list[tuple[int, str]] = []
        self.documents: list[tuple[int, str, bytes, str | None]] = []

    async def send_message(self, chat_id: int, text: str, reply_markup=None, parse_mode: str = "HTML") -> None:
        self.messages.append((chat_id, text, reply_markup))

    async def edit_message_text(self, chat_id: int, message_id: int, text: str, reply_markup=None, parse_mode: str = "HTML") -> None:
        self.edits.append((chat_id, message_id, text, reply_markup))

    async def answer_callback_query(self, callback_query_id: str, text: str | None = None, show_alert: bool = False) -> None:
        self.callbacks.append((callback_query_id, text, show_alert))

    async def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        self.actions.append((chat_id, action))

    async def send_document(self, chat_id: int, filename: str, content_bytes: bytes, caption: str | None = None) -> None:
        self.documents.append((chat_id, filename, content_bytes, caption))


@pytest.fixture
def client():
    with TestClient(app) as c:
        yield c


def _get_admin_headers(client: TestClient) -> dict[str, str]:
    resp = client.post("/api/auth/login", json={"username": "admin", "password": "admin123"})
    assert resp.status_code == 200, resp.text
    return {"Authorization": f"Bearer {resp.json()['access_token']}"}


def _cleanup_telegram_test_rows(db) -> None:
    db.query(TelegramAuditLog).delete(synchronize_session=False)
    db.query(TelegramPairingCode).delete(synchronize_session=False)
    db.query(TelegramBinding).delete(synchronize_session=False)
    db.query(TelegramBotConfig).delete(synchronize_session=False)
    trx_ids = [r[0] for r in db.query(Transaction.id).filter(Transaction.transaction_no == "TRX-TG-B-001").all()]
    if trx_ids:
        db.query(TransactionDetail).filter(TransactionDetail.transaction_id.in_(trx_ids)).delete(synchronize_session=False)
        db.query(Transaction).filter(Transaction.id.in_(trx_ids)).delete(synchronize_session=False)
    db.query(ShiftLog).filter(ShiftLog.shift_number == "TG-SH-B1").delete(synchronize_session=False)
    db.commit()


def test_lifespan_poller_guard_blocks_testing_and_sqlite(monkeypatch):
    monkeypatch.setenv("PYTEST_CURRENT_TEST", "test_case")
    monkeypatch.delenv("FORCE_TELEGRAM_POLLER", raising=False)
    assert should_start_telegram_poller("mysql") is False

    monkeypatch.delenv("PYTEST_CURRENT_TEST", raising=False)
    monkeypatch.delenv("TOKOKU_TESTING", raising=False)
    assert should_start_telegram_poller("sqlite") is False
    assert should_start_telegram_poller("mysql") is True


def test_token_crypto_mask_and_excel_guardrails():
    raw = "123456789:ABCdefGHI_jklMNOpqrSTUvwxYZ98765"
    enc = encrypt_bot_token(raw)
    assert enc and raw not in enc
    assert decrypt_bot_token(enc) == raw
    masked = mask_bot_token(raw)
    assert masked.startswith("123456789:ABC")
    assert "***" in masked
    assert raw not in masked

    # Rentang > 90 hari harus ditolak
    with pytest.raises(ValueError, match="90 hari"):
        parse_export_date_range("2026-01-01:2026-06-01")

    start_d, end_d, slug = parse_export_date_range("week")
    assert (end_d - start_d).days == 6
    assert "_sd_" in slug

    # Streaming workbook + sanitasi CSV/Excel formula injection
    buf = build_excel_bytes(
        headers=["Nama", "Rumus", "Nominal"],
        rows_iter=[["Indomie", "=CMD('calc')", "+1+2"], ["Aqua", "@SUM(A1)", 3500]],
        sheet_name="Uji Ekspor",
    )
    wb = load_workbook(BytesIO(buf.getvalue()))
    ws = wb["Uji Ekspor"]
    rows = list(ws.iter_rows(values_only=True))
    assert rows[1][1] == "'=CMD('calc')"
    assert rows[1][2] == "'+1+2"
    assert rows[2][1] == "'@SUM(A1)"
    assert rows[2][2] == 3500


def test_callback_payloads_fit_telegram_64_byte_limit():
    owner = TelegramUserContext(user_id=1, chat_id=9001, role="OWNER", allowed_stores=None)
    stores = [(i, f"Cabang Sangat Panjang Nomor {i}") for i in range(1, 8)]
    menu = build_main_menu_keyboard(owner)
    for row in menu["inline_keyboard"]:
        for btn in row:
            assert len(btn["callback_data"].encode("utf-8")) <= 64

    kb = build_period_keyboard("omzet", active_period="today", store_token="all", user=owner, stores=stores)
    for row in kb["inline_keyboard"]:
        for btn in row:
            assert len(btn["callback_data"].encode("utf-8")) <= 64


def test_api_telegram_config_pairing_and_toggle_endpoints(client: TestClient):
    with SessionLocal() as db:
        _cleanup_telegram_test_rows(db)

    assert client.get("/api/settings/telegram/config").status_code == 401
    headers = _get_admin_headers(client)

    with patch("app.routers.settings_router.reload_telegram_bot", new=AsyncMock(return_value=False)):
        put_resp = client.put(
            "/api/settings/telegram/config",
            json={"bot_token": "99887766:SecretBotTokenXYZ12345", "is_enabled": True},
            headers=headers,
        )
    assert put_resp.status_code == 200, put_resp.text
    cfg_data = put_resp.json()
    assert cfg_data["has_token"] is True
    assert "SecretBotTokenXYZ12345" not in str(cfg_data)

    get_cfg = client.get("/api/settings/telegram/config", headers=headers)
    assert get_cfg.status_code == 200
    assert "SecretBotTokenXYZ12345" not in get_cfg.text
    assert len(get_cfg.json()["eligible_users"]) >= 1

    admin_uid = get_cfg.json()["eligible_users"][0]["id"]
    otp_resp = client.post(
        "/api/settings/telegram/pair-code",
        json={"user_id": admin_uid, "can_view_hpp": True},
        headers=headers,
    )
    assert otp_resp.status_code == 200, otp_resp.text
    raw_otp = otp_resp.json()["code"]
    assert len(raw_otp) == 6 and raw_otp.isdigit()

    # Pastikan hanya hash tersimpan di DB, bukan OTP plaintext
    with SessionLocal() as db:
        pair_row = db.query(TelegramPairingCode).filter(TelegramPairingCode.user_id == admin_uid).first()
        assert pair_row is not None
        assert pair_row.code_hash != raw_otp
        assert len(pair_row.code_hash) == 64

    # Konsumsi OTP lewat router bot Telegram (/pair)
    tg_router = build_telegram_router(session_factory=SessionLocal)
    bot = _DummyBot()
    asyncio.run(
        tg_router.dispatch_update(
            {"message": {"chat": {"id": 77001122}, "from": {"username": "owner_tg"}, "text": f"/pair {raw_otp}"}},
            bot,
        )
    )
    assert bot.messages and "Pairing Telegram Berhasil" in bot.messages[-1][1]

    # OTP tidak bisa dipakai dua kali
    bot2 = _DummyBot()
    asyncio.run(
        tg_router.dispatch_update(
            {"message": {"chat": {"id": 77009999}, "from": {"username": "stranger"}, "text": f"/pair {raw_otp}"}},
            bot2,
        )
    )
    assert "tidak valid" in bot2.messages[-1][1].lower()

    # Bindings API & Revoke toggle
    b_resp = client.get("/api/settings/telegram/bindings", headers=headers)
    assert b_resp.status_code == 200
    bindings = b_resp.json()
    assert len(bindings) == 1
    bid = bindings[0]["id"]
    assert bindings[0]["is_active"] is True

    tog_resp = client.post(f"/api/settings/telegram/bindings/{bid}/toggle", headers=headers)
    assert tog_resp.status_code == 200
    assert tog_resp.json()["is_active"] is False

    # Setelah di-revoke, bot wajib menolak command dari chat_id tsb
    bot3 = _DummyBot()
    asyncio.run(
        tg_router.dispatch_update(
            {"message": {"chat": {"id": 77001122}, "from": {"username": "owner_tg"}, "text": "/omzet"}},
            bot3,
        )
    )
    assert "belum terhubung" in bot3.messages[-1][1].lower()

    with SessionLocal() as db:
        denied_audit = db.query(TelegramAuditLog).filter(
            TelegramAuditLog.chat_id == 77001122, TelegramAuditLog.status == "DENIED"
        ).first()
        assert denied_audit is not None
        _cleanup_telegram_test_rows(db)


def test_rbac_branch_isolation_hpp_block_and_export_redaction():
    now = get_now_wib_naive()
    with SessionLocal() as db:
        _cleanup_telegram_test_rows(db)
        store_a = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        assert store_a is not None
        store_b = db.query(WarehouseStore).filter(WarehouseStore.code == "TG-CAB-B").first()
        if store_b is None:
            store_b = WarehouseStore(code="TG-CAB-B", name="Cabang TG Timur", is_active=True)
            db.add(store_b)
            db.flush()

        mgr_role = db.query(Role).filter(Role.name == "Manager Cabang TG").first()
        if mgr_role is None:
            mgr_role = Role(
                name="Manager Cabang TG",
                permissions=json.dumps(["settings_telegram", "dashboard_analytics"]),
                is_manager=True,
            )
            db.add(mgr_role)
            db.flush()

        def _ensure_user(uname: str, store_id: int | None) -> User:
            u = db.query(User).filter(User.username == uname).first()
            if u is None:
                u = User(
                    username=uname,
                    full_name=uname.upper(),
                    password_hash=get_password_hash("Pass1234!"),
                    role_id=mgr_role.id,
                    warehouse_store_id=store_id,
                    is_active=True,
                )
                db.add(u)
                db.flush()
            return u

        u_owner = db.query(User).filter(User.username == "admin").first()
        u_mgr_b = _ensure_user("tg_mgr_b", store_b.id)
        u_aud_b = _ensure_user("tg_aud_b", store_b.id)

        cat = db.query(Category).first()
        prod = db.query(Product).filter(Product.sku == "TG-TEST-SKU").first()
        if prod is None:
            prod = Product(
                sku="TG-TEST-SKU",
                barcode="8999900011122",
                name="Minyak Test Telegram 1L",
                category_id=cat.id if cat else None,
                buy_price=12000,
                sell_price=18000,
                min_warehouse_stock=10,
                is_active=True,
            )
            db.add(prod)
            db.flush()

        for st_obj, qty_val in [(store_a, 50), (store_b, 3)]:
            ps = db.query(ProductStock).filter(
                ProductStock.product_id == prod.id,
                ProductStock.warehouse_store_id == st_obj.id,
                ProductStock.rack_shelf_id.is_(None),
            ).first()
            if ps is None:
                db.add(ProductStock(product_id=prod.id, warehouse_store_id=st_obj.id, rack_shelf_id=None, stock_qty=qty_val))
            else:
                ps.stock_qty = qty_val

        shift_b = db.query(ShiftLog).filter(ShiftLog.shift_number == "TG-SH-B1").first()
        if shift_b is None:
            shift_b = ShiftLog(
                shift_number="TG-SH-B1",
                register_no="POS-B1",
                store_id=store_b.id,
                user_id=u_mgr_b.id,
                initial_cash_float=200000,
                status=ShiftStatusEnum.OPEN,
                start_time=now,
            )
            db.add(shift_b)
            db.flush()

        trx_b = db.query(Transaction).filter(Transaction.transaction_no == "TRX-TG-B-001").first()
        if trx_b is None:
            trx_b = Transaction(
                transaction_no="TRX-TG-B-001",
                shift_id=shift_b.id,
                store_id=store_b.id,
                user_id=u_mgr_b.id,
                subtotal=36000,
                discount_promo=0,
                tax=0,
                grand_total=36000,
                payment_method=PaymentMethodEnum.CASH,
                pay_amount=50000,
                change_amount=14000,
                status="COMPLETED",
                created_at=now,
            )
            db.add(trx_b)
            db.flush()
            db.add(TransactionDetail(
                transaction_id=trx_b.id,
                product_id=prod.id,
                qty=2,
                sell_price=18000,
                subtotal=36000,
                line_cost=24000,
            ))

        chat_owner, chat_mgr, chat_aud = 88001, 88002, 88003
        db.add_all([
            TelegramBinding(user_id=u_owner.id, chat_id=chat_owner, username="owner", can_view_hpp=True, is_active=True),
            TelegramBinding(user_id=u_mgr_b.id, chat_id=chat_mgr, username="mgr_b", can_view_hpp=False, is_active=True),
            TelegramBinding(user_id=u_aud_b.id, chat_id=chat_aud, username="aud_b", can_view_hpp=True, is_active=True),
        ])
        db.commit()
        store_a_id, store_b_id = store_a.id, store_b.id

    tg_router = build_telegram_router(session_factory=SessionLocal)

    # 1. MANAGER B: /omzet hanya Cabang B, /omzet <store_a> ditolak, /laba ditolak, /cek sembunyikan HPP, /export tanpa HPP
    bot_mgr = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": "/omzet"}}, bot_mgr))
    assert "Cabang TG Timur" in bot_mgr.messages[-1][1]
    assert "36.000" in bot_mgr.messages[-1][1]

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": f"/omzet {store_a_id}"}}, bot_mgr))
    assert "ditolak" in bot_mgr.messages[-1][1].lower()

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": "/laba"}}, bot_mgr))
    assert "ditolak" in bot_mgr.messages[-1][1].lower()

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": "/cek TG-TEST-SKU"}}, bot_mgr))
    cek_mgr_text = bot_mgr.messages[-1][1]
    assert "Rp18.000" in cek_mgr_text
    assert "HPP" not in cek_mgr_text

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": "/export penjualan today"}}, bot_mgr))
    assert any(act == (chat_mgr, "upload_document") for act in bot_mgr.actions)
    assert len(bot_mgr.documents) == 1
    _, fname_m, xlsx_m, _ = bot_mgr.documents[0]
    assert fname_m.endswith(".xlsx")
    wb_m = load_workbook(BytesIO(xlsx_m))
    headers_m = next(wb_m["Penjualan"].iter_rows(min_row=1, max_row=1, values_only=True))
    assert "Total HPP" not in headers_m
    assert "Margin (%)" not in headers_m

    # Export double-click cooldown check (maks 1x / 30 detik)
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_mgr}, "text": "/export penjualan today"}}, bot_mgr))
    assert "dibatasi" in bot_mgr.messages[-1][1].lower()

    # 2. AUDITOR B: /laba diizinkan untuk Cabang B, /cek tampilkan HPP, /export sertakan kolom HPP & Margin
    bot_aud = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_aud}, "text": "/laba"}}, bot_aud))
    assert "Laba Kotor" in bot_aud.messages[-1][1]
    assert "Cabang TG Timur" in bot_aud.messages[-1][1]

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_aud}, "text": "/cek TG-TEST-SKU"}}, bot_aud))
    assert "HPP:" in bot_aud.messages[-1][1]

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_aud}, "text": "/export penjualan today"}}, bot_aud))
    wb_a = load_workbook(BytesIO(bot_aud.documents[0][2]))
    headers_a = next(wb_a["Penjualan"].iter_rows(min_row=1, max_row=1, values_only=True))
    assert "Total HPP" in headers_a and "Margin (%)" in headers_a

    # 3. OWNER: callback ganti filter memakai editMessageText + multi-cabang tombol + /kas + /stok_kritis
    try:
        bot_own = _DummyBot()
        asyncio.run(tg_router.dispatch_update(
            {"callback_query": {"id": "cq-1", "data": f"rpt:omzet:week:{store_b_id}", "message": {"chat": {"id": chat_owner}, "message_id": 501}}},
            bot_own,
        ))
        assert len(bot_own.edits) == 1
        assert "Cabang TG Timur" in bot_own.edits[0][2]

        asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_owner}, "text": "/kas"}}, bot_own))
        assert "236.000" in bot_own.messages[-1][1]  # 200.000 modal + 36.000 tunai

        asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": chat_owner}, "text": f"/stok_kritis {store_b_id}"}}, bot_own))
        assert "Minyak Test Telegram 1L" in bot_own.messages[-1][1]
    finally:
        with SessionLocal() as db:
            _cleanup_telegram_test_rows(db)


def test_poller_redacts_token_persists_offset_and_stops_on_401():
    assert _redact_token("Failed GET https://api.telegram.org/bot12345:AbCdEf_99/getUpdates") == "Failed GET https://api.telegram.org/bot***/getUpdates"

    class _FakeResp:
        def __init__(self, status_code: int, payload: dict) -> None:
            self.status_code = status_code
            self._payload = payload
            self.text = str(payload)

        def json(self):
            return self._payload

        def raise_for_status(self):
            if self.status_code >= 400:
                import httpx
                req = httpx.Request("GET", "https://api.telegram.org/bot123:SecretXYZ/getUpdates")
                resp = httpx.Response(self.status_code, request=req)
                raise httpx.HTTPStatusError("err", request=req, response=resp)

    saved_offsets: list[int] = []

    class _FakeRouter:
        def __init__(self):
            self.updates = []

        async def dispatch_update(self, upd, bot):
            self.updates.append(upd["update_id"])

    async def _run():
        router = _FakeRouter()
        calls = 0

        class _FakeClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, url, params=None):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return _FakeResp(200, {"ok": True, "result": [{"update_id": 41, "message": {}}]})
                return _FakeResp(401, {"ok": False, "description": "Unauthorized"})

        async def _save_offset(val: int):
            saved_offsets.append(val)

        worker = TelegramPollerWorker(
            bot_token="123:SecretXYZ",
            router=router,
            min_backoff=0.01,
            offset_saver=_save_offset,
        )
        with patch("app.services.telegram.poller.httpx.AsyncClient", _FakeClient):
            worker.start()
            await asyncio.sleep(0.1)
            await worker.stop()
        assert router.updates == [41]
        assert saved_offsets == [42]
        assert "401" in (worker.last_error or "")
        assert "SecretXYZ" not in (worker.last_error or "")

    asyncio.run(_run())


def test_audit_fixes_export_menu_kas_cashier_block_otp_ttl_and_security_headers(client: TestClient):
    from app.auth import create_access_token
    from desktop import telegram_notifier as tn

    # 1. Placeholder bot token tidak memicu outbound HTTP request
    assert tn.is_configured_bot_token("YOUR_TELEGRAM_BOT_TOKEN_HERE") is False
    assert tn.is_configured_bot_token("123:RealTokenABC") is True
    with patch("desktop.telegram_notifier.requests.post") as mock_post:
        ok, msg = tn.send_telegram_msg("Halo", chat_id="12345", token="YOUR_TELEGRAM_BOT_TOKEN_HERE")
        assert ok is False
        assert not mock_post.called

    # 2. X-Request-ID disanitasi di exception handler + CSP ketat untuk respons JSON
    bad_req_resp = client.get(
        "/api/settings/telegram/config",
        headers={"X-Request-ID": "bad\r\ninject<script>alert(1)</script>_" + ("x" * 60)},
    )
    assert bad_req_resp.status_code == 401
    returned_id = bad_req_resp.json()["error"]["request_id"]
    assert len(returned_id) <= 32
    assert "\r" not in returned_id and "<" not in returned_id
    csp_json = bad_req_resp.headers.get("Content-Security-Policy", "")
    assert "default-src 'none'" in csp_json and "'unsafe-inline'" not in csp_json

    headers = _get_admin_headers(client)

    with SessionLocal() as db:
        _cleanup_telegram_test_rows(db)
        store_a = db.query(WarehouseStore).order_by(WarehouseStore.id.asc()).first()
        store_b = db.query(WarehouseStore).filter(WarehouseStore.code == "TG-CAB-B").first()
        if store_b is None:
            store_b = WarehouseStore(code="TG-CAB-B", name="Cabang TG Timur", is_active=True)
            db.add(store_b)
            db.flush()

        cashier_role = db.query(Role).filter(Role.is_manager == False).first()
        if cashier_role is None:
            cashier_role = Role(name="Kasir TG Test", permissions=["pos"], is_manager=False)
            db.add(cashier_role)
            db.flush()

        mgr_role = db.query(Role).filter(Role.name == "Manager Cabang TG").first()
        if mgr_role is None:
            mgr_role = Role(
                name="Manager Cabang TG",
                permissions=json.dumps(["settings_telegram", "dashboard_analytics"]),
                is_manager=True,
            )
            db.add(mgr_role)
            db.flush()
        else:
            perms = json.loads(mgr_role.permissions) if isinstance(mgr_role.permissions, str) else list(mgr_role.permissions or [])
            if "settings_telegram" not in perms:
                perms.append("settings_telegram")
                mgr_role.permissions = json.dumps(perms)

        def _ensure(uname: str, role_obj: Role, store_id: int, tv: int = 1) -> User:
            u = db.query(User).filter(User.username == uname).first()
            if u is None:
                u = User(
                    username=uname,
                    full_name=uname.upper(),
                    password_hash=get_password_hash("Pass1234!"),
                    role_id=role_obj.id,
                    warehouse_store_id=store_id,
                    is_active=True,
                    token_version=tv,
                )
                db.add(u)
                db.flush()
            else:
                u.role_id = role_obj.id
                u.warehouse_store_id = store_id
                u.is_active = True
                u.token_version = tv
            return u

        u_cashier = _ensure("tg_cashier_denied", cashier_role, store_a.id, tv=1)
        u_mgr_b_adm = _ensure("tg_mgr_b_sec", mgr_role, store_b.id, tv=2)
        u_mgr_a_tgt = _ensure("tg_mgr_a_tgt", mgr_role, store_a.id, tv=1)
        db.commit()
        cashier_id, mgr_a_id = u_cashier.id, u_mgr_a_tgt.id
        mgr_b_uname = u_mgr_b_adm.username
        store_b_id = store_b.id

    # 3. JWT tanpa klaim "v" ditolak bila user.token_version > 1 (sudah logout/reset)
    legacy_no_v_tok = create_access_token({"sub": mgr_b_uname})
    assert client.get("/api/settings/telegram/config", headers={"Authorization": f"Bearer {legacy_no_v_tok}"}).status_code == 401

    valid_mgr_b_hdr = {"Authorization": f"Bearer {create_access_token({'sub': mgr_b_uname, 'v': 2})}"}

    # 4. Cashier dikecualikan dari eligible_users dan ditolak saat generate pair-code;
    #    Admin Cabang B ditolak (403) saat generate pair-code untuk user Cabang A
    cfg_data = client.get("/api/settings/telegram/config", headers=headers).json()
    eligible_ids = {u["id"] for u in cfg_data["eligible_users"]}
    assert cashier_id not in eligible_ids

    r_cash = client.post("/api/settings/telegram/pair-code", json={"user_id": cashier_id, "can_view_hpp": False}, headers=headers)
    assert r_cash.status_code == 400

    r_idor = client.post("/api/settings/telegram/pair-code", json={"user_id": mgr_a_id, "can_view_hpp": False}, headers=valid_mgr_b_hdr)
    assert r_idor.status_code == 403

    # 5. OTP yang kedaluwarsa (> 5 menit) ditolak oleh /pair
    expired_code = "654321"
    with SessionLocal() as db:
        db.add(TelegramPairingCode(
            user_id=mgr_a_id,
            code_hash=TelegramPairingService._hash_code(expired_code),
            can_view_hpp=False,
            expires_at=get_now_wib_naive() - timedelta(minutes=1),
        ))
        db.add(TelegramBinding(user_id=mgr_a_id, chat_id=88005, username="mgr_a_exp", can_view_hpp=False, is_active=True))
        db.commit()

    tg_router = build_telegram_router(session_factory=SessionLocal)
    bot_exp = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88099}, "text": f"/pair {expired_code}"}}, bot_exp))
    assert "tidak valid" in bot_exp.messages[-1][1].lower()

    # Plain text dari chat tidak terikat tidak membocorkan nama perintah & kena rate limit
    bot_stranger = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88099}, "text": "halo"}}, bot_stranger))
    assert len(bot_stranger.messages) == 1
    assert "/pair" in bot_stranger.messages[-1][1]
    assert "/omzet" not in bot_stranger.messages[-1][1]
    # Rate limit berlaku pada spam plain text (30 cmd/menit -> ke-31 dibungkam)
    for _ in range(30):
        asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88099}, "text": "spam"}}, bot_stranger))
    assert len(bot_stranger.messages) <= 30

    # Plain text dari user terikat memberi saran perintah yang relevan
    bot_paired_plain = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88005}, "text": "halo"}}, bot_paired_plain))
    assert "/menu" in bot_paired_plain.messages[-1][1]

    # 6. /menu dan tombol Kembali ke Menu untuk MANAGER tidak menampilkan saran /laba,
    #    /export tanpa argumen TIDAK memicu cooldown 30s
    bot_m = _DummyBot()
    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88005}, "text": "/menu"}}, bot_m))
    assert "/laba" not in bot_m.messages[-1][1]

    asyncio.run(tg_router.dispatch_update(
        {"callback_query": {"id": "cq-menu-back", "data": "nav:menu:0:all", "message": {"chat": {"id": 88005}, "message_id": 9}}},
        bot_m,
    ))
    assert len(bot_m.edits) == 1
    assert "/laba" not in bot_m.edits[-1][2]
    assert "/export" in bot_m.edits[-1][2]

    asyncio.run(tg_router.dispatch_update({"message": {"chat": {"id": 88005}, "text": "/export"}}, bot_m))
    assert "Export Excel" in bot_m.messages[-1][1]

    asyncio.run(tg_router.dispatch_update(
        {"callback_query": {"id": "cq-exp-1", "data": "exp:kas:today:all", "message": {"chat": {"id": 88005}, "message_id": 10}}},
        bot_m,
    ))
    assert len(bot_m.documents) == 1
    fname_kas, bytes_kas = bot_m.documents[0][1], bot_m.documents[0][2]
    assert "kas" in fname_kas
    wb_kas = load_workbook(BytesIO(bytes_kas))
    kas_hdrs = next(wb_kas["Posisi Kas"].iter_rows(min_row=1, max_row=1, values_only=True))
    assert "Ekspektasi Kas" in kas_hdrs and "Shift" in kas_hdrs

    # Ekspor stok_kritis langsung dari adapter (menghindari cooldown 30s test yg sama)
    adapter = TelegramReportAdapter(session_factory=SessionLocal)
    fname_st, bytes_st, _ = asyncio.run(adapter.export_report("stok_kritis", "today", [store_b_id], include_hpp=False))
    assert "stok_kritis" in fname_st
    wb_st = load_workbook(BytesIO(bytes_st))
    st_hdrs = next(wb_st["Stok Kritis"].iter_rows(min_row=1, max_row=1, values_only=True))
    assert "SKU" in st_hdrs and "Kekurangan" in st_hdrs

    # 7. Advisory lock poller harus fail-closed ketika DB error
    from app.services.telegram import manager as tg_mgr
    fake_engine = type("_E", (), {"dialect": type("_D", (), {"name": "mysql"})(), "connect": lambda _s: (_ for _ in ()).throw(RuntimeError("db down"))})()
    with patch.object(tg_mgr, "engine", fake_engine), patch.object(tg_mgr, "_LOCK_CONN", None):
        assert tg_mgr._acquire_poller_lock_sync() is False

    try:
        # 8. CLI encrypt_telegram_token --show tidak mencetak token mentah
        from tools import encrypt_telegram_token as ett
        import io, contextlib
        buf_cli = io.StringIO()
        with patch("sys.argv", ["encrypt_telegram_token.py", "--show"]), \
             patch.object(ett, "load_encrypted_token", return_value="999888:SecretCliTokenXYZ123"), \
             contextlib.redirect_stdout(buf_cli):
            assert ett.main() == 0
        assert "SecretCliTokenXYZ123" not in buf_cli.getvalue()
        assert "***" in buf_cli.getvalue()
    finally:
        with SessionLocal() as db:
            _cleanup_telegram_test_rows(db)


def test_poller_continues_batch_on_dispatch_error_and_stops_fast():
    class _FakeResp:
        def __init__(self, payload: dict) -> None:
            self._payload = payload

        def json(self):
            return self._payload

        def raise_for_status(self):
            return None

    class _MixedRouter:
        def __init__(self):
            self.dispatched = []

        async def dispatch_update(self, upd, bot):
            if upd["update_id"] == 100:
                raise RuntimeError("boom https://api.telegram.org/bot123:SecretXYZ/x")
            self.dispatched.append(upd["update_id"])

    saved_offsets: list[int] = []

    async def _run():
        router = _MixedRouter()
        calls = 0

        class _SlowSecondClient:
            def __init__(self, *args, **kwargs):
                pass

            async def __aenter__(self):
                return self

            async def __aexit__(self, *args):
                return False

            async def get(self, url, params=None):
                nonlocal calls
                calls += 1
                if calls == 1:
                    return _FakeResp({"ok": True, "result": [{"update_id": 100}, {"update_id": 101}]})
                await asyncio.sleep(30.0)
                return _FakeResp({"ok": True, "result": []})

        async def _save_offset(val: int):
            saved_offsets.append(val)

        worker = TelegramPollerWorker(
            bot_token="123:SecretXYZ",
            router=router,
            min_backoff=0.01,
            offset_saver=_save_offset,
        )
        with patch("app.services.telegram.poller.httpx.AsyncClient", _SlowSecondClient):
            worker.start()
            await asyncio.sleep(0.05)
            await asyncio.wait_for(worker.stop(), timeout=1.0)
        assert router.dispatched == [101]
        assert saved_offsets == [102]

    asyncio.run(_run())


def test_startup_import_does_not_eagerly_load_openpyxl_or_telegram_poller():
    """Regresi performa startup: import main/settings_router harus lazy terhadap openpyxl & telegram."""
    import os
    import subprocess
    import sys

    env = os.environ.copy()
    env.update({
        "DATABASE_URL": "sqlite:///:memory:",
        "ALLOW_SQLITE_FALLBACK": "true",
        "AUTO_CREATE_DB": "false",
        "TOKOKU_TESTING": "1",
        "DEBUG": "true",
        "SECRET_KEY": "lazy-import-test-secret-key-0123456789abcdef0123456789",
    })
    code = (
        "import sys, main; "
        "assert 'openpyxl' not in sys.modules, 'openpyxl eagerly loaded'; "
        "assert 'app.services.telegram' not in sys.modules, 'telegram package eagerly loaded'; "
        "assert 'app.services.telegram.poller' not in sys.modules, 'telegram poller eagerly loaded'; "
        "from app.services.telegram import get_bot_runtime_status; "
        "assert isinstance(get_bot_runtime_status(), dict); "
        "from app.services.telegram.exporter import parse_export_date_range, build_excel_bytes; "
        "parse_export_date_range('today'); "
        "assert 'openpyxl' not in sys.modules, 'parse_export_date_range loaded openpyxl'; "
        "assert build_excel_bytes(['K'], [[1]]).getbuffer().nbytes > 0; "
        "assert 'openpyxl' in sys.modules"
    )
    proc = subprocess.run([sys.executable, "-c", code], env=env, capture_output=True, text=True, timeout=30)
    assert proc.returncode == 0, f"stdout={proc.stdout}\nstderr={proc.stderr}"
