from __future__ import annotations

import html
import logging
import re
import time
import traceback
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.services.telegram.auth import TelegramAuthService, TelegramUserContext

logger = logging.getLogger("tokoku.telegram.router")


def redact_telegram_token(text: Any) -> str:
    return re.sub(r"(?:bot)?\d{5,15}:[A-Za-z0-9_-]{9,}", "bot***", str(text or ""))

HandlerFunc = Callable[[TelegramUserContext, list[str], "TelegramBotClient"], Awaitable[None]]
CallbackFunc = Callable[[TelegramUserContext, str, dict[str, Any], "TelegramBotClient"], Awaitable[None]]


class TelegramBotClient:
    """Klien HTTP async ringan untuk mengirim/mengedit pesan & dokumen Telegram."""

    def __init__(self, bot_token: str, http_client: httpx.AsyncClient) -> None:
        self._base_url = f"https://api.telegram.org/bot{bot_token}"
        self._client = http_client

    async def _post(self, method: str, *, ignore_not_modified: bool = False, **kwargs: Any) -> dict[str, Any]:
        resp = await self._client.post(f"{self._base_url}/{method}", **kwargs)
        try:
            body = resp.json()
        except Exception:
            body = {}
        if resp.is_error or not body.get("ok", True):
            desc = str(body.get("description") or resp.text or f"HTTP {resp.status_code}")
            if ignore_not_modified and "message is not modified" in desc.lower():
                return body
            raise RuntimeError(f"Telegram {method} gagal ({resp.status_code}): {desc}")
        return body

    async def send_message(
        self,
        chat_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        await self._post("sendMessage", json=payload)

    async def edit_message_text(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        reply_markup: dict[str, Any] | None = None,
        parse_mode: str = "HTML",
    ) -> None:
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": parse_mode,
        }
        if reply_markup is not None:
            payload["reply_markup"] = reply_markup
        await self._post("editMessageText", ignore_not_modified=True, json=payload)

    async def answer_callback_query(
        self,
        callback_query_id: str,
        text: str | None = None,
        show_alert: bool = False,
    ) -> None:
        payload: dict[str, Any] = {"callback_query_id": callback_query_id}
        if text:
            payload["text"] = text
        if show_alert:
            payload["show_alert"] = True
        try:
            await self._post("answerCallbackQuery", json=payload)
        except Exception:
            pass

    async def send_chat_action(self, chat_id: int, action: str = "typing") -> None:
        try:
            await self._post("sendChatAction", json={"chat_id": chat_id, "action": action})
        except Exception:
            pass

    async def send_document(
        self,
        chat_id: int,
        filename: str,
        content_bytes: bytes,
        caption: str | None = None,
    ) -> None:
        files = {
            "document": (
                filename,
                content_bytes,
                "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
            )
        }
        data: dict[str, Any] = {"chat_id": str(chat_id)}
        if caption:
            data["caption"] = caption
        await self._post("sendDocument", data=data, files=files)


class TelegramRouter:
    """Router terpusat untuk slash commands dan inline keyboard callbacks."""

    def __init__(self, auth_service: TelegramAuthService, pair_handler: HandlerFunc | None = None) -> None:
        self._auth = auth_service
        self._pair_handler = pair_handler
        self._commands: dict[str, HandlerFunc] = {}
        self._callbacks: dict[str, CallbackFunc] = {}

    def register_command(self, command: str, handler: HandlerFunc) -> None:
        normalized = command.lower().lstrip("/")
        self._commands[normalized] = handler

    def register_callback(self, prefix: str, handler: CallbackFunc) -> None:
        self._callbacks[prefix.lower()] = handler

    async def dispatch_update(self, update: dict[str, Any], bot: TelegramBotClient) -> None:
        if "message" in update and isinstance(update["message"], dict):
            await self._handle_message(update["message"], bot)
        elif "callback_query" in update and isinstance(update["callback_query"], dict):
            await self._handle_callback(update["callback_query"], bot)

    async def _handle_message(self, message: dict[str, Any], bot: TelegramBotClient) -> None:
        text = (message.get("text") or "").strip()
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        if not text or not chat_id:
            return
        chat_type = str(chat.get("type") or "").lower()
        if (chat_type and chat_type != "private") or int(chat_id) < 0:
            return

        if not text.startswith("/"):
            cid = int(chat_id)
            allowed, _ = self._auth.check_rate_limit(cid, is_export=False)
            if not allowed:
                return
            user = await self._auth.resolve_user(cid)
            if user is None:
                await bot.send_message(
                    chat_id,
                    "Akun Telegram Anda belum terhubung. Kirim <code>/pair KODE_6_DIGIT</code> terlebih dahulu.",
                )
            else:
                await bot.send_message(
                    chat_id,
                    "Gunakan perintah seperti <code>/menu</code>, <code>/omzet</code>, <code>/kas</code>, atau <code>/cek &lt;nama/kode&gt;</code>.",
                )
            return

        parts = text.split()
        raw_cmd = parts[0].split("@")[0].lstrip("/").lower()
        args = parts[1:]

        if raw_cmd == "pair" and self._pair_handler is not None:
            cid = int(chat_id)
            allowed, limit_msg = self._auth.check_rate_limit(cid, is_export=False)
            if not allowed:
                await bot.send_message(cid, limit_msg or "Terlalu banyak percobaan pairing.")
                await self._auth.record_audit(cid, raw_cmd, "***", status="RATE_LIMITED")
                return
            dummy_ctx = TelegramUserContext(
                user_id=0,
                chat_id=cid,
                role="GUEST",
                allowed_stores=[],
                username=(message.get("from") or {}).get("username"),
            )
            paired = await self._pair_handler(dummy_ctx, args, bot)
            pair_status = "DENIED" if paired is False else "OK"
            await self._auth.record_audit(cid, raw_cmd, "***", status=pair_status)
            return

        started = time.perf_counter()
        user = await self._auth.resolve_user(int(chat_id))
        if user is None:
            if raw_cmd == "start":
                await bot.send_message(
                    int(chat_id),
                    "Selamat datang di <b>TOKOKU Bot</b>.\n"
                    "Kirim <code>/pair KODE_6_DIGIT</code> dari menu Pengaturan Telegram di aplikasi desktop TOKOKU untuk menghubungkan akun.",
                )
                return
            await bot.send_message(
                int(chat_id),
                "Akun Telegram ini belum terhubung ke sistem TOKOKU. Minta kode pairing 6 digit dari aplikasi desktop lalu kirim <code>/pair KODE</code>.",
            )
            await self._auth.record_audit(int(chat_id), raw_cmd, " ".join(args), status="DENIED")
            return

        if raw_cmd == "start":
            raw_cmd = "menu"

        is_export = (raw_cmd == "export" and bool(args))
        allowed, limit_msg = self._auth.check_rate_limit(user.chat_id, is_export=is_export)
        if not allowed:
            await bot.send_message(user.chat_id, limit_msg or "Permintaan dibatasi.")
            await self._auth.record_audit(user.chat_id, raw_cmd, " ".join(args), status="RATE_LIMITED")
            return

        handler = self._commands.get(raw_cmd)
        if handler is None:
            await bot.send_message(
                user.chat_id,
                f"Perintah <code>/{html.escape(str(raw_cmd))}</code> tidak dikenali. Ketik <code>/menu</code> untuk melihat daftar menu.",
            )
            return

        try:
            await handler(user, args, bot)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            await self._auth.record_audit(user.chat_id, raw_cmd, " ".join(args), status="OK", duration_ms=elapsed_ms)
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            logger.error("Error command /%s: %s\n%s", raw_cmd, redact_telegram_token(exc), redact_telegram_token(traceback.format_exc()))
            await self._auth.record_audit(user.chat_id, raw_cmd, " ".join(args), status="ERROR", duration_ms=elapsed_ms)
            err_detail = html.escape(str(exc)) if isinstance(exc, ValueError) else "Terjadi kesalahan internal."
            await bot.send_message(user.chat_id, f"Gagal memproses <code>/{html.escape(str(raw_cmd))}</code>: {err_detail}")

    async def _handle_callback(self, callback_query: dict[str, Any], bot: TelegramBotClient) -> None:
        cq_id = str(callback_query.get("id", ""))
        data = str(callback_query.get("data") or "")
        message = callback_query.get("message") or {}
        chat = message.get("chat") or {}
        chat_id = chat.get("id")
        message_id = message.get("message_id")

        if not chat_id or not data:
            if cq_id:
                await bot.answer_callback_query(cq_id)
            return
        chat_type = str(chat.get("type") or "").lower()
        if (chat_type and chat_type != "private") or int(chat_id) < 0:
            return

        started = time.perf_counter()
        user = await self._auth.resolve_user(int(chat_id))
        if user is None:
            if cq_id:
                await bot.answer_callback_query(cq_id, "Akun belum terhubung.")
            await self._auth.record_audit(int(chat_id), "callback", data[:255], status="DENIED")
            return

        is_export = data.startswith("exp:")
        allowed, limit_msg = self._auth.check_rate_limit(user.chat_id, is_export=is_export)
        if not allowed:
            if cq_id:
                await bot.answer_callback_query(cq_id, limit_msg or "Rate limit tercapai.", show_alert=True)
            await self._auth.record_audit(user.chat_id, "callback", data[:255], status="RATE_LIMITED")
            return

        # Format callback_data: <prefix>:<modul>:<periode>:<store_filter>
        segments = data.split(":")
        prefix = segments[0].lower()
        cb_handler = self._callbacks.get(prefix)
        if cb_handler is None:
            if cq_id:
                await bot.answer_callback_query(cq_id, "Aksi tidak dikenali.")
            return

        meta: dict[str, Any] = {
            "callback_query_id": cq_id,
            "chat_id": int(chat_id),
            "message_id": message_id,
            "segments": segments[1:],
        }
        try:
            await cb_handler(user, data, meta, bot)
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            await self._auth.record_audit(user.chat_id, "callback", data[:255], status="OK", duration_ms=elapsed_ms)
            if cq_id:
                await bot.answer_callback_query(cq_id)
        except Exception as exc:
            elapsed_ms = int((time.perf_counter() - started) * 1000)
            logger.error("Error callback %s: %s\n%s", data, redact_telegram_token(exc), redact_telegram_token(traceback.format_exc()))
            await self._auth.record_audit(user.chat_id, "callback", data[:255], status="ERROR", duration_ms=elapsed_ms)
            if cq_id:
                err_detail = str(exc) if isinstance(exc, ValueError) else "Terjadi kesalahan internal."
                await bot.answer_callback_query(cq_id, f"Gagal memproses aksi: {err_detail}"[:180], show_alert=True)