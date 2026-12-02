from __future__ import annotations

import asyncio
import logging
import re
from collections.abc import Awaitable, Callable
from typing import Any

import httpx

from app.services.telegram.router import TelegramBotClient, TelegramRouter

logger = logging.getLogger("tokoku.telegram.poller")


def _redact_token(text: Any) -> str:
    return re.sub(r"bot\d+:[A-Za-z0-9_-]+", "bot***", str(text or ""))


class TelegramPollerWorker:
    """
    Worker long polling berbasis asyncio untuk server POS lokal (di balik NAT/Wi-Fi).
    """

    def __init__(
        self,
        bot_token: str,
        router: TelegramRouter,
        poll_timeout: int = 30,
        request_timeout: float = 40.0,
        min_backoff: float = 2.0,
        max_backoff: float = 60.0,
        initial_offset: int | None = None,
        offset_saver: Callable[[int], Awaitable[None]] | None = None,
        on_status_change: Callable[[str | None], None] | None = None,
    ) -> None:
        self._bot_token = bot_token
        self._router = router
        self._poll_timeout = poll_timeout
        self._request_timeout = request_timeout
        self._min_backoff = min_backoff
        self._max_backoff = max_backoff

        self._offset: int | None = initial_offset
        self._offset_saver = offset_saver
        self._on_status_change = on_status_change
        self._stop_event = asyncio.Event()
        self._task: asyncio.Task[None] | None = None
        self.last_error: str | None = None

    @property
    def is_running(self) -> bool:
        return self._task is not None and not self._task.done()

    def start(self) -> asyncio.Task[None]:
        if self._task is None or self._task.done():
            self._stop_event.clear()
            self._task = asyncio.create_task(self._run_loop(), name="telegram_long_poller")
        return self._task

    async def stop(self) -> None:
        self._stop_event.set()
        if self._task is not None:
            try:
                await asyncio.wait_for(self._task, timeout=5.0)
            except asyncio.TimeoutError:
                self._task.cancel()
                try:
                    await self._task
                except asyncio.CancelledError:
                    pass
            finally:
                self._task = None

    async def _run_loop(self) -> None:
        backoff = self._min_backoff
        url = f"https://api.telegram.org/bot{self._bot_token}/getUpdates"

        limits = httpx.Limits(max_connections=10, max_keepalive_connections=5)
        timeout = httpx.Timeout(self._request_timeout, connect=10.0)

        async with httpx.AsyncClient(timeout=timeout, limits=limits) as client:
            bot = TelegramBotClient(bot_token=self._bot_token, http_client=client)

            while not self._stop_event.is_set():
                params: dict[str, Any] = {"timeout": self._poll_timeout}
                if self._offset is not None:
                    params["offset"] = self._offset

                try:
                    poll_task = asyncio.create_task(client.get(url, params=params))
                    stop_task = asyncio.create_task(self._stop_event.wait())
                    try:
                        done, pending = await asyncio.wait(
                            {poll_task, stop_task},
                            return_when=asyncio.FIRST_COMPLETED,
                        )
                        for t in pending:
                            t.cancel()
                        if pending:
                            await asyncio.gather(*pending, return_exceptions=True)
                    except BaseException:
                        for t in (poll_task, stop_task):
                            if not t.done():
                                t.cancel()
                        await asyncio.gather(poll_task, stop_task, return_exceptions=True)
                        raise
                    if stop_task in done and poll_task not in done:
                        break
                    resp = poll_task.result()
                    resp.raise_for_status()
                    body = resp.json()

                    if not body.get("ok"):
                        raise RuntimeError(f"Telegram getUpdates returned ok=false: {body}")

                    updates: list[dict[str, Any]] = body.get("result") or []
                    offset_changed = False
                    for upd in updates:
                        upd_id = upd.get("update_id")
                        if isinstance(upd_id, int):
                            self._offset = upd_id + 1
                            offset_changed = True
                        try:
                            await self._router.dispatch_update(upd, bot)
                        except asyncio.CancelledError:
                            raise
                        except Exception as disp_err:
                            logger.warning(
                                "Gagal memproses update Telegram (%s): %s",
                                upd_id,
                                _redact_token(disp_err),
                            )

                    if offset_changed and self._offset is not None and self._offset_saver is not None:
                        try:
                            await self._offset_saver(self._offset)
                        except Exception as save_err:
                            logger.warning("Gagal menyimpan last_update_id Telegram: %s", _redact_token(save_err))

                    self.last_error = None
                    if self._on_status_change:
                        self._on_status_change(None)
                    backoff = self._min_backoff

                except asyncio.CancelledError:
                    break
                except httpx.HTTPStatusError as http_exc:
                    code = http_exc.response.status_code if http_exc.response is not None else 0
                    clean_err = _redact_token(http_exc)
                    self.last_error = f"HTTP {code}: {clean_err}"
                    if self._on_status_change:
                        self._on_status_change(self.last_error)
                    if code == 401:
                        logger.error("Token Bot Telegram tidak valid (401). Menghentikan worker polling.")
                        break
                    logger.warning("Telegram poller gangguan HTTP %s (%s), retry dalam %.1fs", code, clean_err, backoff)
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                    except asyncio.TimeoutError:
                        backoff = min(backoff * 2.0, self._max_backoff)
                except Exception as exc:
                    clean_err = _redact_token(exc)
                    self.last_error = clean_err
                    if self._on_status_change:
                        self._on_status_change(self.last_error)
                    logger.warning("Telegram poller gangguan (%s), retry dalam %.1fs", clean_err, backoff)
                    try:
                        await asyncio.wait_for(self._stop_event.wait(), timeout=backoff)
                    except asyncio.TimeoutError:
                        backoff = min(backoff * 2.0, self._max_backoff)

        logger.info("Telegram poller berhenti dengan bersih.")