from __future__ import annotations

import html
from typing import Any, Protocol

from app.services.telegram.auth import TelegramUserContext
from app.services.telegram.handlers.common import build_main_menu_keyboard, build_main_menu_text
from app.services.telegram.router import TelegramBotClient


class TelegramPairingPort(Protocol):
    """Kontrak untuk memverifikasi dan mengikat kode pairing OTP 6 digit ke chat_id."""

    async def consume_pairing_code(
        self,
        code: str,
        chat_id: int,
        username: str | None = None,
    ) -> dict[str, Any] | None:
        """
        Memvalidasi OTP (belum kedaluwarsa, belum terpakai), menandai OTP terpakai,
        serta membuat/mengaktifkan binding Telegram untuk user_id terkait.
        Mengembalikan record binding jika sukses, atau None jika tidak valid/kedaluwarsa.
        """
        ...


class TelegramPairingHandlers:
    def __init__(self, pairing_port: TelegramPairingPort) -> None:
        self._pairing = pairing_port

    async def handle_pair(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> bool:
        raw_code = args[0].strip() if args else ""
        if not raw_code or not raw_code.isdigit() or len(raw_code) != 6:
            await bot.send_message(
                user.chat_id,
                "Format perintah: <code>/pair KODE_6_DIGIT</code>\n"
                "Minta kode pairing 6 digit dari menu Pengaturan Telegram di aplikasi desktop TOKOKU.",
            )
            return False

        binding = await self._pairing.consume_pairing_code(
            code=raw_code,
            chat_id=user.chat_id,
            username=user.username,
        )
        if not binding:
            await bot.send_message(
                user.chat_id,
                "⛔ Kode pairing tidak valid, sudah digunakan, atau sudah kedaluwarsa (masa berlaku 5 menit).",
            )
            return False

        role = str(binding.get("role") or "MANAGER").upper()
        allowed_stores = binding.get("allowed_stores")
        store_summary = (
            "Semua Cabang"
            if allowed_stores is None
            else (
                f"Cabang ID: {', '.join(str(s) for s in allowed_stores)}"
                if allowed_stores
                else "Belum ada cabang"
            )
        )

        bound_ctx = TelegramUserContext(
            user_id=int(binding["user_id"]),
            chat_id=int(binding["chat_id"]),
            role=role,
            allowed_stores=list(allowed_stores) if isinstance(allowed_stores, (list, tuple, set)) else None,
            username=binding.get("username") or user.username,
        )

        text = (
            "✅ <b>Pairing Telegram Berhasil!</b>\n"
            f"Role: <code>{html.escape(role)}</code> | Cakupan: <code>{html.escape(store_summary)}</code>\n\n"
            "Gunakan menu di bawah atau ketik <code>/menu</code> kapan saja."
        )
        await bot.send_message(user.chat_id, text, reply_markup=build_main_menu_keyboard(bound_ctx))
        return True

    async def handle_nav_menu_callback(
        self,
        user: TelegramUserContext,
        data: str,
        meta: dict[str, Any],
        bot: TelegramBotClient,
    ) -> None:
        """
        Menangani callback navigasi menu utama:
        - nav:menu:0:all -> kembali ke menu utama dengan editMessageText
        """
        if not data.startswith("nav:menu"):
            return

        chat_id = int(meta["chat_id"])
        message_id = meta.get("message_id")
        text = build_main_menu_text(user)
        markup = build_main_menu_keyboard(user)

        if message_id:
            await bot.edit_message_text(chat_id, int(message_id), text, reply_markup=markup)
        else:
            await bot.send_message(chat_id, text, reply_markup=markup)
