from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Never

from ..errors import KaeporaError

if TYPE_CHECKING:
    from .result import Err, Ok

__all__ = [
    "NOTHING",
    "Nothing",
    "Option",
    "Some",
    "UnwrapError",
    "option",
]


class UnwrapError(KaeporaError):
    pass


@dataclass(frozen=True, slots=True)
class Some[T]:
    """Present branch of Option[T]. All chaining methods evaluate their callbacks."""

    value: T

    def is_some(self) -> Literal[True]:
        return True

    def is_none(self) -> Literal[False]:
        return False

    def map[U](self, fn: Callable[[T], U]) -> Some[U]:
        return Some(fn(self.value))

    async def map_async[U](self, fn: Callable[[T], Awaitable[U]]) -> Some[U]:
        return Some(await fn(self.value))

    def and_then[U](self, fn: Callable[[T], Option[U]]) -> Option[U]:
        return fn(self.value)

    async def and_then_async[U](
        self,
        fn: Callable[[T], Awaitable[Option[U]]],
    ) -> Option[U]:
        return await fn(self.value)

    def filter(self, predicate: Callable[[T], bool]) -> Option[T]:
        return self if predicate(self.value) else NOTHING

    def or_else[U](self, fn: Callable[[], Option[U]]) -> Some[T]:
        del fn
        return self

    def unwrap(self) -> T:
        return self.value

    def expect(self, message: str) -> T:
        del message
        return self.value

    def unwrap_or(self, default: object) -> T:
        del default
        return self.value

    def unwrap_or_else(self, fn: Callable[[], object]) -> T:
        del fn
        return self.value

    def to_nullable(self) -> T:
        return self.value

    def ok_or(self, error: object) -> Ok[T]:
        del error
        from .result import Ok

        return Ok(self.value)

    def ok_or_else(self, fn: Callable[[], object]) -> Ok[T]:
        del fn
        from .result import Ok

        return Ok(self.value)


@dataclass(frozen=True, slots=True)
class Nothing:
    """Absent branch of Option[T].

    Chaining methods short-circuit without invoking callbacks. unwrap() and expect()
    raise UnwrapError.
    """

    def is_some(self) -> Literal[False]:
        return False

    def is_none(self) -> Literal[True]:
        return True

    def map[U](self, fn: Callable[[Any], U]) -> Nothing:
        del fn
        return self

    async def map_async[U](self, fn: Callable[[Any], Awaitable[U]]) -> Nothing:
        del fn
        return self

    def and_then[U](self, fn: Callable[[Any], Option[U]]) -> Nothing:
        del fn
        return self

    async def and_then_async[U](
        self,
        fn: Callable[[Any], Awaitable[Option[U]]],
    ) -> Nothing:
        del fn
        return self

    def filter(self, predicate: Callable[[Any], bool]) -> Nothing:
        del predicate
        return self

    def or_else[U](self, fn: Callable[[], Option[U]]) -> Option[U]:
        return fn()

    def unwrap(self) -> Never:
        raise UnwrapError("Called unwrap() on Nothing.")

    def expect(self, message: str) -> Never:
        raise UnwrapError(message)

    def unwrap_or[U](self, default: U) -> U:
        return default

    def unwrap_or_else[U](self, fn: Callable[[], U]) -> U:
        return fn()

    def to_nullable(self) -> None:
        return None

    def ok_or[E](self, error: E) -> Err[E]:
        from .result import Err

        return Err(error)

    def ok_or_else[E](self, fn: Callable[[], E]) -> Err[E]:
        from .result import Err

        return Err(fn())


type Option[T] = Some[T] | Nothing

NOTHING = Nothing()


def option[T](value: T | None) -> Option[T]:
    return NOTHING if value is None else Some(value)
