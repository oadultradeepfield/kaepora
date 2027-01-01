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
    CHAT = "chat"
    USER = "user"
    CHAT_USER = "chat_user"
    GLOBAL = "global"


@dataclass(frozen=True, slots=True)
class StateKey[T]:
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
