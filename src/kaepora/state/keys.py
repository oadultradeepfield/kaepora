from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from enum import StrEnum
from typing import Any, Protocol

__all__ = [
    "DefaultStateKey",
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
class BaseStateKey[T]:
    name: str
    scope: StateScope | None = field(default=None, kw_only=True)
    ttl: int | None = field(default=None, kw_only=True)
    encode: Callable[[T], Any] | None = field(default=None, kw_only=True)
    decode: Callable[[Any], T] | None = field(default=None, kw_only=True)

    def __post_init__(self) -> None:
        if not self.name:
            raise ValueError("StateKey name must not be empty.")

        if self.ttl is not None and self.ttl <= 0:
            raise ValueError("StateKey ttl must be a positive integer.")


@dataclass(frozen=True, slots=True)
class StateKey[T](BaseStateKey[T]):
    """Typed descriptor co-locating key name, default, scope, TTL, and JSON codecs.

    Enforces static type checks on ScopedState.get and ScopedState.set. Runtime schema
    validation only runs when you provide a decode callable.
    """

    default: T = field(default=UNSET, kw_only=True)

    @staticmethod
    def with_default[V](
        name: str,
        default: V,
        *,
        scope: StateScope | None = None,
        ttl: int | None = None,
        encode: Callable[[V], Any] | None = None,
        decode: Callable[[Any], V] | None = None,
    ) -> DefaultStateKey[V]:
        """Build a DefaultStateKey whose ScopedState.get() return type is V, not V | None."""
        return DefaultStateKey(
            name,
            default,
            scope=scope,
            ttl=ttl,
            encode=encode,
            decode=decode,
        )


@dataclass(frozen=True, slots=True)
class DefaultStateKey[T](BaseStateKey[T]):
    """Typed state key with a required default value so ScopedState.get() returns T."""

    default: T

    def __post_init__(self) -> None:
        # Use two-argument super because Python 3.12 @dataclass(slots=True)
        # binds zero-arg super() to the pre-slotted class object.
        super(DefaultStateKey, self).__post_init__()
        if self.default is UNSET:
            raise ValueError("DefaultStateKey requires a default value.")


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
