from __future__ import annotations

import time
from collections.abc import Callable

from .keys import StateScope

__all__ = ["MemoryStateStore"]


class MemoryStateStore:
    """In-memory StateStore with lazy TTL expiry.

    Inject a custom monotonic clock in tests to advance expiration without sleeping.
    """

    def __init__(
        self,
        *,
        prefix: str = "kaepora",
        scope: StateScope = StateScope.CHAT,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self._prefix = prefix
        self._default_scope = scope
        self._clock = clock
        self._data: dict[str, tuple[str, float | None]] = {}

    @property
    def prefix(self) -> str:
        return self._prefix

    @property
    def default_scope(self) -> StateScope:
        return self._default_scope

    async def get_raw(self, key: str) -> str | None:
        entry = self._data.get(key)
        if entry is None:
            return None

        value, expires_at = entry
        if expires_at is not None and self._clock() >= expires_at:
            self._data.pop(key, None)
            return None

        return value

    async def put_raw(
        self,
        key: str,
        value: str,
        *,
        ttl: int | None = None,
    ) -> None:
        if ttl is not None and ttl <= 0:
            raise ValueError("ttl must be a positive integer.")

        expires_at = self._clock() + ttl if ttl is not None else None
        self._data[key] = (value, expires_at)

    async def delete_raw(self, key: str) -> None:
        self._data.pop(key, None)

    def clear(self) -> None:
        self._data.clear()
