from __future__ import annotations

from typing import Any

from .keys import StateScope

__all__ = ["KVStateStore"]


class KVStateStore:
    """StateStore adapter for a Cloudflare Workers KV namespace binding.

    Set prefix to isolate SDK keys when sharing one KV namespace with other Worker data.
    Forwards positive TTL values to KV as expirationTtl.
    """

    def __init__(
        self,
        kv: Any,
        *,
        prefix: str = "kaepora",
        scope: StateScope = StateScope.CHAT,
    ) -> None:
        if kv is None:
            raise ValueError("KV namespace binding must not be None.")

        self._kv = kv
        self._prefix = prefix
        self._default_scope = scope

    @property
    def prefix(self) -> str:
        return self._prefix

    @property
    def default_scope(self) -> StateScope:
        return self._default_scope

    async def get_raw(self, key: str) -> str | None:
        value = await self._kv.get(key)
        return None if value is None else str(value)

    async def put_raw(
        self,
        key: str,
        value: str,
        *,
        ttl: int | None = None,
    ) -> None:
        if ttl is not None:
            if ttl <= 0:
                raise ValueError("ttl must be a positive integer.")

            await self._kv.put(key, value, expirationTtl=ttl)
        else:
            await self._kv.put(key, value)

    async def delete_raw(self, key: str) -> None:
        await self._kv.delete(key)
