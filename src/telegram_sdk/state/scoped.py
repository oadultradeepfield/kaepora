from __future__ import annotations

import json
from typing import Any, overload

from ..errors import StateError
from .keys import UNSET, StateKey, StateScope, StateStore

__all__ = ["ScopedState"]


class ScopedState:
    def __init__(
        self,
        store: StateStore,
        *,
        chat_id: int | None,
        user_id: int | None,
    ) -> None:
        self._store = store
        self._chat_id = chat_id
        self._user_id = user_id

    @overload
    async def get[T](
        self,
        key: StateKey[T],
        *,
        scope: StateScope | None = None,
    ) -> T | None: ...

    @overload
    async def get[T, D](
        self,
        key: StateKey[T],
        default: D,
        *,
        scope: StateScope | None = None,
    ) -> T | D: ...

    @overload
    async def get(
        self,
        key: str,
        default: Any = None,
        *,
        scope: StateScope | None = None,
    ) -> Any: ...

    async def get(
        self,
        key: StateKey[Any] | str,
        default: Any = UNSET,
        *,
        scope: StateScope | None = None,
    ) -> Any:
        storage_key = self._resolve_key(key, scope)
        raw = await self._store.get_raw(storage_key)
        if raw is None:
            return _resolve_default(key, default)

        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as err:
            raise StateError(f"Corrupted JSON stored at key {storage_key!r}.") from err

        if isinstance(key, StateKey) and key.decode is not None:
            return key.decode(decoded)

        return decoded

    @overload
    async def set[T](
        self,
        key: StateKey[T],
        value: T,
        *,
        ttl: int | None = None,
        scope: StateScope | None = None,
    ) -> None: ...

    @overload
    async def set(
        self,
        key: str,
        value: Any,
        *,
        ttl: int | None = None,
        scope: StateScope | None = None,
    ) -> None: ...

    async def set(
        self,
        key: StateKey[Any] | str,
        value: Any,
        *,
        ttl: int | None = None,
        scope: StateScope | None = None,
    ) -> None:
        storage_key = self._resolve_key(key, scope)

        if isinstance(key, StateKey):
            effective_ttl = ttl if ttl is not None else key.ttl
            payload = key.encode(value) if key.encode is not None else value
        else:
            effective_ttl = ttl
            payload = value

        serialized = json.dumps(payload, separators=(",", ":"))
        await self._store.put_raw(storage_key, serialized, ttl=effective_ttl)

    async def delete(
        self,
        key: StateKey[Any] | str,
        *,
        scope: StateScope | None = None,
    ) -> None:
        storage_key = self._resolve_key(key, scope)
        await self._store.delete_raw(storage_key)

    def _resolve_key(
        self,
        key: StateKey[Any] | str,
        scope_override: StateScope | None,
    ) -> str:
        if isinstance(key, StateKey):
            name = key.name
            scope = scope_override or key.scope or self._store.default_scope
        else:
            if not key:
                raise ValueError("State key name must not be empty.")

            name = key
            scope = scope_override or self._store.default_scope

        prefix = f"{self._store.prefix}:" if self._store.prefix else ""

        if scope is StateScope.GLOBAL:
            return f"{prefix}global:{name}"

        if scope is StateScope.CHAT:
            if self._chat_id is None:
                raise StateError("CHAT state scope requires a chat_id on the update.")

            return f"{prefix}chat:{self._chat_id}:{name}"

        if scope is StateScope.USER:
            if self._user_id is None:
                raise StateError("USER state scope requires a user_id on the update.")

            return f"{prefix}user:{self._user_id}:{name}"

        if scope is StateScope.CHAT_USER:
            if self._chat_id is None or self._user_id is None:
                raise StateError(
                    "CHAT_USER state scope requires both chat_id and user_id."
                )

            return f"{prefix}chat:{self._chat_id}:user:{self._user_id}:{name}"

        raise StateError(f"Unsupported StateScope: {scope!r}")


def _resolve_default(key: StateKey[Any] | str, explicit_default: Any) -> Any:
    if explicit_default is not UNSET:
        return explicit_default

    if isinstance(key, StateKey) and key.default is not UNSET:
        return key.default

    return None
