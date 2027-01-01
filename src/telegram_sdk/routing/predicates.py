from __future__ import annotations

import inspect
from collections.abc import Awaitable, Callable

from ..context import Context
from ..models import Callback, Message
from ..state import StateScope

__all__ = [
    "Predicate",
    "and_",
    "at_step",
    "eval_predicate",
    "has_document",
    "has_photo",
    "has_text",
    "has_voice",
    "is_group",
    "is_private",
    "not_",
    "or_",
]

type Predicate[E] = Callable[[Context, E], bool | Awaitable[bool]]


def has_text(ctx: Context, msg: Message) -> bool:
    del ctx
    return msg.text is not None


def has_photo(ctx: Context, msg: Message) -> bool:
    del ctx
    return msg.has_photo


def has_document(ctx: Context, msg: Message) -> bool:
    del ctx
    return msg.has_document


def has_voice(ctx: Context, msg: Message) -> bool:
    del ctx
    return msg.has_voice


def is_private(ctx: Context, event: Message | Callback) -> bool:
    del event
    return ctx.chat is not None and ctx.chat.type == "private"


def is_group(ctx: Context, event: Message | Callback) -> bool:
    del event
    return ctx.chat is not None and ctx.chat.type in {"group", "supergroup"}


def at_step(
    step: str,
    *,
    key: str = "__session__",
    store: str | None = None,
    scope: StateScope | None = None,
) -> Predicate[Message | Callback]:
    """Match updates whose SessionState.step equals step. Performs one store read per check."""

    async def _matches(ctx: Context, event: Message | Callback) -> bool:
        del event
        session_state = await ctx.session(key=key, store=store, scope=scope).get()
        return session_state.step == step

    return _matches


def and_[E](*predicates: Predicate[E]) -> Predicate[E]:
    """Combine sync and async predicates with short-circuit logical AND."""

    async def _combined(ctx: Context, event: E) -> bool:
        for predicate in predicates:
            if not await eval_predicate(predicate, ctx, event):
                return False

        return True

    return _combined


def or_[E](*predicates: Predicate[E]) -> Predicate[E]:
    """Combine sync and async predicates with short-circuit logical OR."""

    async def _combined(ctx: Context, event: E) -> bool:
        for predicate in predicates:
            if await eval_predicate(predicate, ctx, event):
                return True

        return False

    return _combined


def not_[E](predicate: Predicate[E]) -> Predicate[E]:
    async def _negated(ctx: Context, event: E) -> bool:
        return not await eval_predicate(predicate, ctx, event)

    return _negated


async def eval_predicate[E](
    predicate: Predicate[E] | None,
    ctx: Context,
    event: E,
) -> bool:
    if predicate is None:
        return True

    result = predicate(ctx, event)
    if inspect.isawaitable(result):
        return bool(await result)

    return bool(result)
