from __future__ import annotations

import copy
import json
from typing import Any, overload

from .._fp import NOTHING, Option, Some, option, unwrap_or_raise
from ..errors import StateError
from .keys import UNSET, BaseStateKey, DefaultStateKey, StateKey, StateScope, StateStore

__all__ = ["ScopedState"]


class ScopedState:
    """JSON-serialized, scope-aware view over a StateStore.

    Scope resolves in order: explicit scope argument, StateKey.scope, then
    store.default_scope. Raises StateError when a required chat_id or user_id is
    missing or when stored JSON is invalid.
    """

    def __init__(
        self,
        store: StateStore,
        *,
        chat_id: int | None = None,
        user_id: int | None = None,
    ) -> None:
        self._store = store
        self._chat_id = chat_id
        self._user_id = user_id

    def for_chat(self, chat_id: int) -> ScopedState:
        """Return a view bound to chat_id and keep the current user_id."""
        return ScopedState(self._store, chat_id=chat_id, user_id=self._user_id)

    def for_user(self, user_id: int) -> ScopedState:
        """Return a view bound to user_id and keep the current chat_id."""
        return ScopedState(self._store, chat_id=self._chat_id, user_id=user_id)

    def scoped(
        self,
        *,
        chat_id: int | None = None,
        user_id: int | None = None,
    ) -> ScopedState:
        """Return a view bound only to the given chat_id and user_id."""
        return ScopedState(self._store, chat_id=chat_id, user_id=user_id)

    @overload
    async def get[T](
        self,
        key: DefaultStateKey[T],
        *,
        scope: StateScope | None = None,
    ) -> T: ...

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
        key: BaseStateKey[T],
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
        key: BaseStateKey[Any] | str,
        default: Any = UNSET,
        *,
        scope: StateScope | None = None,
    ) -> Any:
        """Read and JSON-decode a key. Preserve falsy stored values such as 0 and False.

        When absent, return the explicit default, then StateKey.default, then None.
        """
        found = await self._load_opt(key, scope)
        return found.unwrap_or_else(lambda: _resolve_default(key, default))

    @overload
    async def set[T](
        self,
        key: BaseStateKey[T],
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
        key: BaseStateKey[Any] | str,
        value: Any,
        *,
        ttl: int | None = None,
        scope: StateScope | None = None,
    ) -> None:
        storage_key = self._resolve_key(key, scope)

        if isinstance(key, BaseStateKey):
            effective_ttl = ttl if ttl is not None else key.ttl
            payload = key.encode(value) if key.encode is not None else value
        else:
            effective_ttl = ttl
            payload = value

        serialized = json.dumps(payload, separators=(",", ":"))
        await self._store.put_raw(storage_key, serialized, ttl=effective_ttl)

    async def delete(
        self,
        key: BaseStateKey[Any] | str,
        *,
        scope: StateScope | None = None,
    ) -> None:
        storage_key = self._resolve_key(key, scope)
        await self._store.delete_raw(storage_key)

    async def _load_opt(
        self,
        key: BaseStateKey[Any] | str,
        scope: StateScope | None,
    ) -> Option[Any]:
        storage_key = self._resolve_key(key, scope)
        raw = await self._store.get_raw(storage_key)
        if raw is None:
            return NOTHING

        try:
            decoded = json.loads(raw)
        except json.JSONDecodeError as err:
            raise StateError(f"Corrupted JSON stored at key {storage_key!r}.") from err

        if isinstance(key, BaseStateKey) and key.decode is not None:
            return Some(key.decode(decoded))

        return Some(decoded)

    def _resolve_key(
        self,
        key: BaseStateKey[Any] | str,
        scope_override: StateScope | None,
    ) -> str:
        if isinstance(key, BaseStateKey):
            name = key.name
            key_scope = key.scope
        else:
            if not key:
                raise ValueError("State key name must not be empty.")

            name = key
            key_scope = None

        if scope_override is not None:
            scope = scope_override
        elif key_scope is not None:
            scope = key_scope
        else:
            scope = self._store.default_scope

        prefix = f"{self._store.prefix}:" if self._store.prefix else ""

        if scope is StateScope.GLOBAL:
            return f"{prefix}global:{name}"

        if scope is StateScope.CHAT:
            chat_id = unwrap_or_raise(
                option(self._chat_id).ok_or_else(
                    lambda: StateError(
                        "CHAT state scope requires a chat_id. "
                        "Call for_chat(chat_id) when outside an update."
                    )
                )
            )

            return f"{prefix}chat:{chat_id}:{name}"

        if scope is StateScope.USER:
            user_id = unwrap_or_raise(
                option(self._user_id).ok_or_else(
                    lambda: StateError(
                        "USER state scope requires a user_id. "
                        "Call for_user(user_id) when outside an update."
                    )
                )
            )

            return f"{prefix}user:{user_id}:{name}"

        if scope is StateScope.CHAT_USER:
            pair = (
                option(self._chat_id)
                .and_then(
                    lambda chat_id: option(self._user_id).map(lambda user_id: (chat_id, user_id))
                )
                .ok_or_else(
                    lambda: StateError("CHAT_USER state scope requires both chat_id and user_id.")
                )
            )

            chat_id, user_id = unwrap_or_raise(pair)
            return f"{prefix}chat:{chat_id}:user:{user_id}:{name}"

        raise StateError(f"Unsupported StateScope: {scope!r}")


def _resolve_default(key: BaseStateKey[Any] | str, explicit_default: Any) -> Any:
    if explicit_default is not UNSET:
        return explicit_default

    if isinstance(key, (StateKey, DefaultStateKey)) and key.default is not UNSET:
        if isinstance(key.default, (list, dict, set)):
            return copy.deepcopy(key.default)

        return key.default

    return None
