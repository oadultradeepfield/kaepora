from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Protocol

__all__ = [
    "StateKey",
    "StateScope",
    "StateStore",
]

UNSET: Any = object()


class StateScope(StrEnum):
    """Key isolation level prepended to state keys.

    CHAT formats as chat:{chat_id}:{key}. USER formats as user:{user_id}:{key}.
    CHAT_USER formats as chat:{chat_id}:user:{user_id}:{key}. GLOBAL formats as
    global:{key}.
    """

    CHAT = "chat"
    USER = "user"
    CHAT_USER = "chat_user"
    GLOBAL = "global"


@dataclass(frozen=True, slots=True)
class StateKey[T]:
    """Typed descriptor co-locating key name, default, scope, TTL, and JSON codecs.

    Enforces static type checks on ScopedState.get and ScopedState.set. Runtime schema
    validation only runs when you provide a decode callable.
    """

    name: str
    default: T = UNSET
    scope: StateScope | None = None
    ttl: int | None = None
    encode: Callable[[T], Any] | None = None
    decode: Callable[[Any], T] | None = None

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("StateKey name must not be empty.")

        if self.ttl is not None and self.ttl <= 0:
            raise ValueError("StateKey ttl must be a positive integer.")


class StateStore(Protocol):
    @property
    def prefix(self) -> str: ...

    @property
    def default_scope(self) -> StateScope: ...

    async def get_raw(self, key: str) -> str | None: ...

    async def put_raw(
        self,
        key: str,
        value: str,
        *,
        ttl: int | None = None,
    ) -> None: ...

    async def delete_raw(self, key: str) -> None: ...
