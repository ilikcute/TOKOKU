from __future__ import annotations

import asyncio
import time
from dataclasses import dataclass, field
from typing import Any


@dataclass(frozen=True)
class TelegramUserContext:
    user_id: int
    chat_id: int
    role: str  # "OWNER" | "MANAGER" | "AUDITOR"
    allowed_stores: list[int] | None  # None = akses semua cabang (khusus OWNER)
    username: str | None = None

    def can_access_store(self, store_id: int | None) -> bool:
        if self.role == "OWNER" or self.allowed_stores is None:
            return True
        if store_id is None:
            return False
        return store_id in self.allowed_stores

    def can_view_margin_and_hpp(self) -> bool:
        return self.role in {"OWNER", "AUDITOR"}


@dataclass
class _RateBucket:
    timestamps: list[float] = field(default_factory=list)


class TelegramAuthService:
    """
    Lapisan keamanan untuk memvalidasi chat_id, hak akses role/cabang,
    dan rate limiting per pengguna.
    """

    def __init__(
        self,
        binding_repository: Any,
        audit_repository: Any | None = None,
        max_requests_per_minute: int = 10,
        export_cooldown_seconds: float = 30.0,
    ) -> None:
        self._bindings = binding_repository
        self._audit = audit_repository
        self._max_rpm = max_requests_per_minute
        self._export_cooldown = export_cooldown_seconds
        self._buckets: dict[int, _RateBucket] = {}
        self._last_export_at: dict[int, float] = {}
        self._export_locks: dict[int, asyncio.Lock] = {}

    def get_export_lock(self, chat_id: int) -> asyncio.Lock:
        if len(self._export_locks) > 512:
            idle_keys = [k for k, lk in self._export_locks.items() if not lk.locked()]
            for k in idle_keys[:256]:
                self._export_locks.pop(k, None)
        return self._export_locks.setdefault(chat_id, asyncio.Lock())

    async def resolve_user(self, chat_id: int) -> TelegramUserContext | None:
        """
        Mengambil binding aktif berdasarkan chat_id.
        Sesuaikan pemanggilan repository dengan lapisan DB/ORM TOKOKU.
        """
        record = await self._bindings.get_active_by_chat_id(chat_id)
        if not record or not record.get("is_active", True):
            return None

        raw_stores = record.get("allowed_stores")
        allowed_stores = list(raw_stores) if isinstance(raw_stores, (list, tuple, set)) else None

        return TelegramUserContext(
            user_id=int(record["user_id"]),
            chat_id=int(record["chat_id"]),
            role=str(record["role"]).upper(),
            allowed_stores=allowed_stores,
            username=record.get("username"),
        )

    def check_rate_limit(self, chat_id: int, is_export: bool = False) -> tuple[bool, str | None]:
        now = time.monotonic()

        bucket = self._buckets.setdefault(chat_id, _RateBucket())
        cutoff = now - 60.0
        bucket.timestamps = [ts for ts in bucket.timestamps if ts > cutoff]

        if len(self._buckets) > 512:
            stale = [cid for cid, b in self._buckets.items() if not any(ts > cutoff for ts in b.timestamps)]
            for cid in stale[:256]:
                self._buckets.pop(cid, None)

        if len(self._last_export_at) > 512:
            exp_stale = [cid for cid, ts in self._last_export_at.items() if (now - ts) >= self._export_cooldown]
            for cid in exp_stale[:256]:
                self._last_export_at.pop(cid, None)

        if len(bucket.timestamps) >= self._max_rpm:
            return False, "Terlalu banyak permintaan dalam 1 menit. Tunggu sebentar lalu coba lagi."

        if is_export:
            last_exp = self._last_export_at.get(chat_id, 0.0)
            elapsed = now - last_exp
            if elapsed < self._export_cooldown:
                wait_sec = int(self._export_cooldown - elapsed) + 1
                return False, f"Ekspor Excel dibatasi. Coba lagi dalam {wait_sec} detik."
            self._last_export_at[chat_id] = now

        bucket.timestamps.append(now)
        return True, None

    async def record_audit(
        self,
        chat_id: int,
        command: str,
        params: str | None = None,
        status: str = "OK",
        duration_ms: int | None = None,
    ) -> None:
        if self._audit is None:
            return
        await self._audit.log_command(
            chat_id=chat_id,
            command=command,
            params=params,
            status=status,
            duration_ms=duration_ms,
        )