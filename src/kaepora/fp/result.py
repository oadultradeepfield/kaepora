from __future__ import annotations

from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any, Literal, Never

from ..errors import UnwrapError

if TYPE_CHECKING:
    from .option import Nothing, Some

__all__ = [
    "Err",
    "Ok",
    "Result",
    "unwrap_or_raise",
]


@dataclass(frozen=True, slots=True)
class Ok[T]:
    """Success branch of Result[T, E]. Error callbacks short-circuit unchanged."""

    value: T

    def is_ok(self) -> Literal[True]:
        return True

    def is_err(self) -> Literal[False]:
        return False

    def map[U](self, fn: Callable[[T], U]) -> Ok[U]:
        return Ok(fn(self.value))

    async def map_async[U](self, fn: Callable[[T], Awaitable[U]]) -> Ok[U]:
        return Ok(await fn(self.value))

    def map_err[F](self, fn: Callable[[Any], F]) -> Ok[T]:
        del fn
        return self

    def and_then[U, F](self, fn: Callable[[T], Result[U, F]]) -> Result[U, F]:
        return fn(self.value)

    async def and_then_async[U, F](
        self,
        fn: Callable[[T], Awaitable[Result[U, F]]],
    ) -> Result[U, F]:
        return await fn(self.value)

    def or_else[U, F](self, fn: Callable[[Any], Result[U, F]]) -> Ok[T]:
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

    def unwrap_or_else(self, fn: Callable[[Any], object]) -> T:
        del fn
        return self.value

    def unwrap_err(self) -> Never:
        raise UnwrapError(f"Called unwrap_err() on Ok({self.value!r}).")

    def ok(self) -> Some[T]:
        from .option import Some

        return Some(self.value)

    def err(self) -> Nothing:
        from .option import NOTHING

        return NOTHING


@dataclass(frozen=True, slots=True)
class Err[E]:
    """Failure branch of Result[T, E].

    Value callbacks short-circuit unchanged. unwrap() and expect() raise UnwrapError and
    chain self.error via __cause__ when it is a BaseException.
    """

    error: E

    def is_ok(self) -> Literal[False]:
        return False

    def is_err(self) -> Literal[True]:
        return True

    def map[U](self, fn: Callable[[Any], U]) -> Err[E]:
        del fn
        return self

    async def map_async[U](self, fn: Callable[[Any], Awaitable[U]]) -> Err[E]:
        del fn
        return self

    def map_err[F](self, fn: Callable[[E], F]) -> Err[F]:
        return Err(fn(self.error))

    def and_then[U, F](self, fn: Callable[[Any], Result[U, F]]) -> Err[E]:
        del fn
        return self

    async def and_then_async[U, F](
        self,
        fn: Callable[[Any], Awaitable[Result[U, F]]],
    ) -> Err[E]:
        del fn
        return self

    def or_else[U, F](self, fn: Callable[[E], Result[U, F]]) -> Result[U, F]:
        return fn(self.error)

    def unwrap(self) -> Never:
        if isinstance(self.error, BaseException):
            raise UnwrapError(f"Called unwrap() on Err({self.error!r}).") from (self.error)

        raise UnwrapError(f"Called unwrap() on Err({self.error!r}).")

    def expect(self, message: str) -> Never:
        if isinstance(self.error, BaseException):
            raise UnwrapError(message) from self.error

        raise UnwrapError(message)

    def unwrap_or[U](self, default: U) -> U:
        return default

    def unwrap_or_else[U](self, fn: Callable[[E], U]) -> U:
        return fn(self.error)

    def unwrap_err(self) -> E:
        return self.error

    def ok(self) -> Nothing:
        from .option import NOTHING

        return NOTHING

    def err(self) -> Some[E]:
        from .option import Some

        return Some(self.error)


type Result[T, E] = Ok[T] | Err[E]


def unwrap_or_raise[T, E: BaseException](result: Result[T, E]) -> T:
    """Return Ok.value or raise Err.error directly."""
    match result:
        case Ok(value):
            return value
        case Err(error):
            raise error
