from __future__ import annotations

import asyncio
import html
from typing import Any

from app.services.telegram.auth import TelegramAuthService, TelegramUserContext
from app.services.telegram.handlers.common import (
    TelegramReportPort,
    build_export_menu_keyboard,
    build_main_menu_keyboard,
    build_main_menu_text,
    build_period_keyboard,
    build_store_only_keyboard,
    format_idr,
    format_qty,
    resolve_target_stores,
)
from app.services.telegram.router import TelegramBotClient


def _parse_period_and_store(args: list[str]) -> tuple[str, int | None]:
    """
    Mendukung argumen fleksibel:
    - /omzet -> ("today", None)
    - /omzet week -> ("week", None)
    - /omzet month 2 -> ("month", 2)
    - /omzet 2 -> ("today", 2)
    """
    period = "today"
    store_id: int | None = None
    valid_periods = {"today", "hari", "hari_ini", "week", "minggu", "minggu_ini", "month", "bulan", "bulan_ini"}

    for token in args:
        low = token.lower()
        if low in valid_periods:
            if low in {"week", "minggu", "minggu_ini"}:
                period = "week"
            elif low in {"month", "bulan", "bulan_ini"}:
                period = "month"
            else:
                period = "today"
        elif token.isdigit():
            store_id = int(token)

    return period, store_id


class TelegramReportHandlers:
    def __init__(self, report_port: TelegramReportPort, auth_service: TelegramAuthService | None = None) -> None:
        self._reports = report_port
        self._auth = auth_service
        self._fallback_locks: dict[int, asyncio.Lock] = {}

    async def _get_stores_safe(self, user: TelegramUserContext) -> list[tuple[int, str]]:
        if user.role != "OWNER" or user.allowed_stores is not None:
            return []
        list_fn = getattr(self._reports, "list_stores", None)
        if list_fn is None:
            return []
        try:
            return await list_fn()
        except Exception:
            return []

    def _export_lock(self, chat_id: int) -> asyncio.Lock:
        if self._auth is not None:
            return self._auth.get_export_lock(chat_id)
        return self._fallback_locks.setdefault(chat_id, asyncio.Lock())

    async def handle_menu(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        await bot.send_message(user.chat_id, build_main_menu_text(user), reply_markup=build_main_menu_keyboard(user))

    async def handle_omzet(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        period, req_store = _parse_period_and_store(args)
        store_ids, err = resolve_target_stores(user, req_store)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        data = await self._reports.get_sales_summary(period=period, store_ids=store_ids)
        text = self._render_sales_text(data)
        store_token = str(req_store) if req_store is not None else "all"
        stores = await self._get_stores_safe(user)
        markup = build_period_keyboard("omzet", active_period=period, store_token=store_token, user=user, stores=stores)
        await bot.send_message(user.chat_id, text, reply_markup=markup)

    async def handle_kas(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        _, req_store = _parse_period_and_store(args)
        store_ids, err = resolve_target_stores(user, req_store)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        rows = await self._reports.get_cash_drawer_status(store_ids=store_ids)
        if not rows:
            await bot.send_message(user.chat_id, "ℹ️ Tidak ada data shift/laci kas untuk cakupan cabang ini.")
            return

        store_token = str(req_store) if req_store is not None else "all"
        stores = await self._get_stores_safe(user)
        markup = build_store_only_keyboard("kas", "today", store_token, user, stores=stores)
        await bot.send_message(user.chat_id, self._render_cash_text(rows), reply_markup=markup)

    async def handle_stok_kritis(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        _, req_store = _parse_period_and_store(args)
        store_ids, err = resolve_target_stores(user, req_store)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        items = await self._reports.get_critical_stock(store_ids=store_ids, limit=15)
        if not items:
            await bot.send_message(user.chat_id, "✅ Tidak ada SKU yang berada di bawah batas stok minimum.")
            return

        lines = ["<b>⚠️ Daftar Stok Kritis (Maks. 15 SKU)</b>"]
        for idx, it in enumerate(items, start=1):
            cur_s = format_qty(it.current_stock)
            min_s = format_qty(it.min_stock)
            unit_s = html.escape(it.unit)
            lines.append(
                f"{idx}. <b>{html.escape(it.name)}</b> (<code>{html.escape(it.sku)}</code>)\n"
                f"   Cabang: {html.escape(it.store_name)} | Sisa: <b>{cur_s}</b> {unit_s} (Min: {min_s} {unit_s})"
            )

        lines.append("\nGunakan <code>/export stok_kritis</code> untuk mengunduh daftar lengkap (<code>.xlsx</code>).")
        store_token = str(req_store) if req_store is not None else "all"
        stores = await self._get_stores_safe(user)
        extra_export = [[{"text": "📥 Export Stok Kritis (.xlsx)", "callback_data": f"exp:stok_kritis:today:{store_token}"[:64]}]]
        markup = build_store_only_keyboard("stok", "crit", store_token, user, stores=stores, extra_rows=extra_export)
        await bot.send_message(user.chat_id, "\n".join(lines), reply_markup=markup)

    async def handle_cek(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        keyword = " ".join(args).strip()
        if not keyword:
            await bot.send_message(
                user.chat_id,
                "Format perintah: <code>/cek &lt;nama barang / SKU / barcode&gt;</code>\nContoh: <code>/cek indomie goreng</code>",
            )
            return

        store_ids, err = resolve_target_stores(user, None)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        include_hpp = user.can_view_margin_and_hpp()
        products = await self._reports.search_products(
            keyword=keyword,
            store_ids=store_ids,
            include_hpp=include_hpp,
            limit=5,
        )
        if not products:
            await bot.send_message(user.chat_id, f"🔍 Produk dengan kata kunci <code>{html.escape(keyword)}</code> tidak ditemukan.")
            return

        blocks: list[str] = [f"<b>🔎 Hasil Pencarian:</b> <code>{html.escape(keyword)}</code>"]
        for p in products:
            hpp_line = ""
            if include_hpp and p.hpp is not None:
                hpp_line = f"\n• HPP: <code>{format_idr(p.hpp)}</code>"

            store_lines = []
            for st_name, qty in p.stock_by_store.items():
                store_lines.append(f"  - {html.escape(st_name)}: <b>{format_qty(qty)}</b> {html.escape(p.unit)}")
            stock_block = "\n".join(store_lines) if store_lines else "  - Tidak ada data stok"

            blocks.append(
                f"\n<b>{html.escape(p.name)}</b> (<code>{html.escape(p.sku)}</code>)\n"
                f"• Harga Jual: <b>{format_idr(p.sell_price)}</b> / {html.escape(p.unit)}"
                f"{hpp_line}\n"
                f"• Stok per Cabang:\n{stock_block}"
            )

        await bot.send_message(user.chat_id, "\n".join(blocks))

    async def handle_laba(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        # RBAC ketat: HPP & margin profit hanya untuk OWNER dan AUDITOR
        if not user.can_view_margin_and_hpp():
            await bot.send_message(
                user.chat_id,
                "⛔ Akses ditolak: Informasi HPP, laba kotor, dan margin hanya tersedia untuk <b>OWNER</b> atau <b>AUDITOR</b>.",
            )
            return

        period, req_store = _parse_period_and_store(args)
        store_ids, err = resolve_target_stores(user, req_store)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        profit = await self._reports.get_profit_summary(period=period, store_ids=store_ids)
        text = (
            f"<b>📈 Ringkasan Laba Kotor ({html.escape(profit.period_label)})</b>\n"
            f"Cakupan: <b>{html.escape(profit.store_label)}</b>\n\n"
            f"• Penjualan Bersih: {format_idr(profit.net_sales)}\n"
            f"• Total HPP: {format_idr(profit.hpp_total)}\n"
            f"• Laba Kotor: <b>{format_idr(profit.gross_profit)}</b>\n"
            f"• Margin Kotor: <b>{profit.margin_pct:.2f}%</b>"
        )
        store_token = str(req_store) if req_store is not None else "all"
        stores = await self._get_stores_safe(user)
        markup = build_period_keyboard("laba", active_period=period, store_token=store_token, user=user, stores=stores)
        await bot.send_message(user.chat_id, text, reply_markup=markup)

    async def handle_export(
        self,
        user: TelegramUserContext,
        args: list[str],
        bot: TelegramBotClient,
    ) -> None:
        if not args:
            await bot.send_message(
                user.chat_id,
                "<b>📥 Export Excel (.xlsx)</b>\n"
                "Format: <code>/export &lt;penjualan|stok_kritis|kas&gt; [periode] [store_id]</code>\n"
                "Contoh: <code>/export penjualan 2026-11</code> atau pilih di bawah:",
                reply_markup=build_export_menu_keyboard("all"),
            )
            return

        kind = args[0].strip().lower()
        period_token = "today"
        req_store: int | None = None
        for tok in args[1:]:
            if tok.isdigit() and len(tok) <= 5:
                req_store = int(tok)
            else:
                period_token = tok
        await self._execute_export(user, kind, period_token, req_store, bot)

    async def handle_export_menu_callback(
        self,
        user: TelegramUserContext,
        data: str,
        meta: dict[str, Any],
        bot: TelegramBotClient,
    ) -> None:
        chat_id = int(meta["chat_id"])
        message_id = meta.get("message_id")
        store_token = str(user.allowed_stores[0]) if (user.allowed_stores and len(user.allowed_stores) == 1) else "all"
        text = (
            "<b>📥 Export Laporan Excel (.xlsx)</b>\n"
            "Pilih jenis laporan di bawah atau ketik <code>/export penjualan YYYY-MM</code> (maks. 90 hari)."
        )
        markup = build_export_menu_keyboard(store_token)
        if message_id:
            await bot.edit_message_text(chat_id, int(message_id), text, reply_markup=markup)
        else:
            await bot.send_message(chat_id, text, reply_markup=markup)

    async def handle_export_callback(
        self,
        user: TelegramUserContext,
        data: str,
        meta: dict[str, Any],
        bot: TelegramBotClient,
    ) -> None:
        segments: list[str] = meta.get("segments") or []
        if len(segments) < 3:
            return
        kind, period_token, store_token = segments[0], segments[1], segments[2]
        req_store = int(store_token) if store_token.isdigit() else None
        await self._execute_export(user, kind, period_token, req_store, bot)

    async def _execute_export(
        self,
        user: TelegramUserContext,
        kind: str,
        period_token: str,
        req_store: int | None,
        bot: TelegramBotClient,
    ) -> None:
        store_ids, err = resolve_target_stores(user, req_store)
        if err:
            await bot.send_message(user.chat_id, f"⛔ {html.escape(err)}")
            return

        lock = self._export_lock(user.chat_id)
        if lock.locked():
            await bot.send_message(user.chat_id, "⏳ Ekspor sebelumnya sedang diproses. Mohon tunggu sebentar.")
            return

        async with lock:
            await bot.send_chat_action(user.chat_id, "upload_document")
            filename, xlsx_bytes, caption = await self._reports.export_report(
                kind=kind,
                period_token=period_token,
                store_ids=store_ids,
                include_hpp=user.can_view_margin_and_hpp(),
            )
            await bot.send_document(user.chat_id, filename, xlsx_bytes, caption=caption)

    async def handle_report_callback(
        self,
        user: TelegramUserContext,
        data: str,
        meta: dict[str, Any],
        bot: TelegramBotClient,
    ) -> None:
        """
        Menangani callback_data format: rpt:<modul>:<periode>:<store_token>
        Memperbarui pesan yang sama dengan editMessageText agar chat tetap ringkas.
        """
        segments: list[str] = meta.get("segments") or []
        if len(segments) < 3:
            return

        module_key, period, store_token = segments[0], segments[1], segments[2]
        req_store = int(store_token) if store_token.isdigit() else None
        store_ids, err = resolve_target_stores(user, req_store)

        chat_id = int(meta["chat_id"])
        message_id = meta.get("message_id")

        if err:
            if message_id:
                await bot.edit_message_text(chat_id, int(message_id), f"⛔ {html.escape(err)}")
            return

        stores = await self._get_stores_safe(user)
        if module_key == "omzet":
            sales = await self._reports.get_sales_summary(period=period, store_ids=store_ids)
            text = self._render_sales_text(sales)
            markup = build_period_keyboard("omzet", active_period=period, store_token=store_token, user=user, stores=stores)
        elif module_key == "laba":
            if not user.can_view_margin_and_hpp():
                text = "⛔ Akses ditolak: Laporan laba/margin khusus <b>OWNER</b> dan <b>AUDITOR</b>."
                markup = {"inline_keyboard": [[{"text": "⬅️ Menu Utama", "callback_data": "nav:menu:0:all"}]]}
            else:
                profit = await self._reports.get_profit_summary(period=period, store_ids=store_ids)
                text = (
                    f"<b>📈 Ringkasan Laba Kotor ({html.escape(profit.period_label)})</b>\n"
                    f"Cakupan: <b>{html.escape(profit.store_label)}</b>\n\n"
                    f"• Penjualan Bersih: {format_idr(profit.net_sales)}\n"
                    f"• Total HPP: {format_idr(profit.hpp_total)}\n"
                    f"• Laba Kotor: <b>{format_idr(profit.gross_profit)}</b>\n"
                    f"• Margin Kotor: <b>{profit.margin_pct:.2f}%</b>"
                )
                markup = build_period_keyboard("laba", active_period=period, store_token=store_token, user=user, stores=stores)
        elif module_key == "kas":
            rows = await self._reports.get_cash_drawer_status(store_ids=store_ids)
            text = self._render_cash_text(rows) if rows else "ℹ️ Tidak ada data kas."
            markup = build_store_only_keyboard("kas", "today", store_token, user, stores=stores)
        elif module_key == "stok":
            items = await self._reports.get_critical_stock(store_ids=store_ids, limit=15)
            lines = ["<b>⚠️ Daftar Stok Kritis (Maks. 15 SKU)</b>"]
            for idx, it in enumerate(items, start=1):
                lines.append(
                    f"{idx}. <b>{html.escape(it.name)}</b> (<code>{html.escape(it.sku)}</code>) — "
                    f"Sisa: <b>{format_qty(it.current_stock)}</b> / Min: {format_qty(it.min_stock)} {html.escape(it.unit)}"
                )
            text = "\n".join(lines) if items else "✅ Semua stok aman di atas batas minimum."
            extra_export = [[{"text": "📥 Export Stok Kritis (.xlsx)", "callback_data": f"exp:stok_kritis:today:{store_token}"[:64]}]]
            markup = build_store_only_keyboard("stok", "crit", store_token, user, stores=stores, extra_rows=extra_export)
        else:
            return

        if message_id:
            await bot.edit_message_text(chat_id, int(message_id), text, reply_markup=markup)
        else:
            await bot.send_message(chat_id, text, reply_markup=markup)

    def _render_cash_text(self, rows: list[Any]) -> str:
        blocks: list[str] = ["<b>💰 Posisi Laci Kas & Status Shift</b>"]
        for item in rows:
            variance_line = ""
            if item.variance is not None:
                v_icon = "✅" if item.variance == 0 else "⚠️"
                variance_line = f"\n• Selisih Kas: {v_icon} <b>{format_idr(item.variance)}</b>"
            eod_line = f"\n• EOD Terakhir: <code>{html.escape(item.last_eod_at)}</code>" if item.last_eod_at else ""
            blocks.append(
                f"\n<b>{html.escape(item.store_label)}</b> (<code>{html.escape(item.shift_status)}</code>)\n"
                f"• Modal Awal: {format_idr(item.opening_cash)}\n"
                f"• Penjualan Tunai: {format_idr(item.cash_sales)}\n"
                f"• Kas Masuk / Keluar: +{format_idr(item.cash_in)} / -{format_idr(item.cash_out)}\n"
                f"• Ekspektasi Sistem: <b>{format_idr(item.expected_cash)}</b>\n"
                f"• Kas Aktual: <b>{format_idr(item.actual_cash)}</b>"
                f"{variance_line}{eod_line}"
            )
        return "\n".join(blocks)

    def _render_sales_text(self, data: Any) -> str:
        pay_lines = []
        for method, amt in (data.payment_breakdown or {}).items():
            pay_lines.append(f"  - {html.escape(str(method))}: {format_idr(amt)}")
        pay_block = "\n".join(pay_lines) if pay_lines else "  - Tidak ada transaksi"

        return (
            f"<b>📊 Laporan Omzet ({html.escape(data.period_label)})</b>\n"
            f"Cakupan: <b>{html.escape(data.store_label)}</b>\n\n"
            f"• Penjualan Kotor: {format_idr(data.gross_sales)}\n"
            f"• Diskon: -{format_idr(data.discount_total)}\n"
            f"• Retur: -{format_idr(data.return_total)}\n"
            f"• Penjualan Bersih: <b>{format_idr(data.net_sales)}</b>\n"
            f"• Jumlah Transaksi: <b>{int(data.transaction_count)}</b>\n"
            f"• Rincian Metode Bayar:\n{pay_block}"
        )