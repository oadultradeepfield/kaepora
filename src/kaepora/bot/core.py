from __future__ import annotations

import functools
import inspect
import logging
from collections.abc import Awaitable, Callable, Iterable, Mapping, Sequence
from dataclasses import dataclass
from typing import Any, Self, cast, overload

from ..context import Context, ScheduledContext
from ..errors import ConfigurationError
from ..messenger import Messenger
from ..models import Callback, Command, Message, ParseMode, ScheduledEvent, Update
from ..routing import (
    CallbackPattern,
    Predicate,
    eval_predicate,
    normalize_command_name,
    parse_command,
)
from ..state import StateStore, StateStores
from ..transport import TelegramAPI, Transport, WorkersFetchTransport
from .guards import is_authorized, merge_ids
from .setup import publish_commands, register_webhook
from .workers import ResponseFactory, WaitUntil, handle_webhook_http

__all__ = ["Bot"]

logger = logging.getLogger(__name__)

_NO_HANDLER: Any = object()

type ContextHandler = Callable[[Context], Awaitable[Any]]
type CommandHandler = Callable[[Context, Command], Awaitable[Any]] | ContextHandler
type CallbackHandler = Callable[[Context, Callback], Awaitable[Any]] | ContextHandler
type MessageHandler = Callable[[Context, Message], Awaitable[Any]] | ContextHandler
type ScheduledContextHandler = Callable[[ScheduledContext], Awaitable[Any]]
type ScheduledHandler = (
    Callable[[ScheduledContext, ScheduledEvent], Awaitable[Any]] | ScheduledContextHandler
)
type UnauthorizedHandler = ContextHandler
type ErrorHandler = Callable[[Context, Exception], Awaitable[Any]]


@dataclass(frozen=True, slots=True)
class _CommandRoute:
    name: str
    handler: Callable[[Context, Command], Awaitable[Any]]
    description: str | None = None


@dataclass(frozen=True, slots=True)
class _CallbackRoute:
    pattern: CallbackPattern
    handler: Callable[[Context, Callback], Awaitable[Any]]
    when: Predicate[Callback] | None = None


@dataclass(frozen=True, slots=True)
class _MessageRoute:
    handler: Callable[[Context, Message], Awaitable[Any]]
    when: Predicate[Message] | None = None


@dataclass(frozen=True, slots=True)
class _ScheduledRoute:
    handler: Callable[[ScheduledContext, ScheduledEvent], Awaitable[Any]]
    crons: frozenset[str] | None = None

    def matches(self, cron: str) -> bool:
        return self.crons is None or cron in self.crons


class Bot:
    """Declarative Telegram router designed for per-request Cloudflare Workers bindings.

    Register routes once at module import time and bind token, state, and env on each
    request. Updates pass through allowlist checks first, then callback routes, then
    registered commands, and finally message routes in registration order.
    """

    def __init__(
        self,
        *,
        parse_mode: ParseMode | str | None = ParseMode.HTML,
        bot_username: str | None = None,
        auto_ack: bool = True,
    ) -> None:
        self._parse_mode = parse_mode
        self._bot_username = bot_username.lstrip("@").lower() if bot_username else None
        self._auto_ack = auto_ack
        self._allowed_chats: set[int] = set()
        self._allowed_users: set[int] = set()
        self._commands: dict[str, _CommandRoute] = {}
        self._callback_routes: list[_CallbackRoute] = []
        self._message_routes: list[_MessageRoute] = []
        self._scheduled_routes: list[_ScheduledRoute] = []
        self._unauthorized_handler: UnauthorizedHandler | None = None
        self._error_handler: ErrorHandler | None = None

    def allow_chats(self, chat_ids: Iterable[int]) -> Self:
        """Restrict handling to these chat IDs.

        Runtime allowed_chats passed to handle_update merge with this set. If allow_users
        is also set, an update must match both lists.
        """
        self._allowed_chats.update(int(chat_id) for chat_id in chat_ids)
        return self

    def allow_users(self, user_ids: Iterable[int]) -> Self:
        """Restrict handling to these user IDs.

        Runtime allowed_users passed to handle_update merge with this set. If allow_chats
        is also set, an update must match both lists.
        """
        self._allowed_users.update(int(user_id) for user_id in user_ids)
        return self

    def command(
        self,
        name: str,
        handler: CommandHandler,
        *,
        description: str | None = None,
    ) -> Self:
        """Register a slash command handler.

        Normalizes leading slashes and case. Commands run before message routes so escape
        commands like /cancel bypass stateful message handlers. Set description to include
        this command in sync_commands().
        """
        normalized = normalize_command_name(name)

        self._commands[normalized] = _CommandRoute(
            name=normalized,
            handler=_adapt_handler(handler),
            description=description,
        )

        return self

    def callback(
        self,
        pattern: str,
        handler: CallbackHandler,
        *,
        when: Predicate[Callback] | None = None,
    ) -> Self:
        """Register an inline button callback handler in first-match order.

        Accepts either (ctx, callback) or (ctx). Pattern parameters populate
        callback.params. When auto_ack is enabled, the router calls ctx.ack() after the
        handler finishes unless the handler already acknowledged it.
        """
        compiled = CallbackPattern.compile(pattern)

        self._callback_routes.append(
            _CallbackRoute(pattern=compiled, handler=_adapt_handler(handler), when=when)
        )

        return self

    def message(
        self,
        handler: MessageHandler,
        *,
        when: Predicate[Message] | None = None,
    ) -> Self:
        """Register a message handler evaluated in registration order.

        Accepts either (ctx, message) or (ctx). The first route whose optional when
        predicate returns True handles the message.
        """
        self._message_routes.append(_MessageRoute(handler=_adapt_handler(handler), when=when))
        return self

    @overload
    def scheduled(self, handler: ScheduledHandler, /) -> Self: ...

    @overload
    def scheduled(
        self,
        cron: str | Iterable[str],
        handler: ScheduledHandler,
        /,
    ) -> Self: ...

    def scheduled(
        self,
        cron_or_handler: str | Iterable[str] | ScheduledHandler,
        handler: Any = _NO_HANDLER,
        /,
    ) -> Self:
        """Register a Cloudflare Cron Trigger handler.

        Pass scheduled("0 9 * * *", handler) or scheduled(("...", "..."), handler) to match
        specific wrangler.toml cron expressions. Pass scheduled(handler) to match every
        trigger. Handlers accept (ctx, event) or (ctx). All matching handlers run in
        registration order.
        """
        if handler is _NO_HANDLER:
            if not callable(cron_or_handler):
                raise ConfigurationError("scheduled() requires a handler callable.")

            crons: frozenset[str] | None = None
            target: Any = cron_or_handler
        else:
            if not callable(handler):
                raise ConfigurationError("scheduled() requires a handler callable.")

            crons = _normalize_crons(cron_or_handler)
            target = handler

        self._scheduled_routes.append(
            _ScheduledRoute(handler=_adapt_handler(cast(ScheduledHandler, target)), crons=crons)
        )

        return self

    def on_unauthorized(self, handler: UnauthorizedHandler) -> Self:
        self._unauthorized_handler = handler
        return self

    def on_error(self, handler: ErrorHandler) -> Self:
        self._error_handler = handler
        return self

    async def handle_worker_request(
        self,
        request: Any,
        *,
        token: str,
        webhook_secret: str | None = None,
        transport: Transport | None = None,
        state: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        env: Any = None,
        allowed_chats: Iterable[int] | None = None,
        allowed_users: Iterable[int] | None = None,
        wait_until: WaitUntil | None = None,
        background: bool = False,
        response_factory: ResponseFactory | None = None,
    ) -> Any:
        """Handle a Cloudflare Workers webhook fetch request.

        Runs handlers inline by default. Pass background=True with wait_until=ctx.waitUntil
        when a handler may exceed Telegram's webhook response timeout.
        """
        return await handle_webhook_http(
            request,
            dispatch=lambda payload: self.handle_update(
                payload,
                token=token,
                transport=transport,
                state=state,
                stores=stores,
                env=env,
                allowed_chats=allowed_chats,
                allowed_users=allowed_users,
            ),
            webhook_secret=webhook_secret,
            wait_until=wait_until,
            background=background,
            response_factory=response_factory,
        )

    async def handle_update(
        self,
        raw_update: Mapping[str, Any],
        *,
        token: str,
        transport: Transport | None = None,
        state: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        env: Any = None,
        allowed_chats: Iterable[int] | None = None,
        allowed_users: Iterable[int] | None = None,
        reraise: bool = False,
    ) -> bool:
        """Dispatch one update and return True when a route handles it.

        Unhandled exceptions route to on_error or log when reraise is False so webhooks
        return HTTP 200 and Telegram stops retrying.
        """
        update = Update.from_dict(raw_update)
        messenger = self._make_messenger(token, transport)

        bound_stores = StateStores.bind(
            state,
            stores,
            chat_id=update.chat_id,
            user_id=update.user_id,
        )

        ctx = Context(
            update=update,
            messenger=messenger,
            stores=bound_stores,
            env=env,
        )

        effective_chats = merge_ids(self._allowed_chats, allowed_chats)
        effective_users = merge_ids(self._allowed_users, allowed_users)

        try:
            if not is_authorized(update, effective_chats, effective_users):
                if self._unauthorized_handler is not None:
                    await self._unauthorized_handler(ctx)

                return False

            if update.callback is not None:
                return await self._dispatch_callback(ctx, update.callback)

            if update.message is not None:
                return await self._dispatch_message(ctx, update.message)

            return False
        # Top-level webhook boundary: isolate handler failures from the HTTP response.
        except Exception as err:
            if self._error_handler is not None:
                await self._error_handler(ctx, err)
                return False

            if reraise:
                raise

            logger.exception(
                "Unhandled error while processing Telegram update %s",
                update.update_id,
            )

            return False

    async def handle_scheduled(
        self,
        controller: Any = None,
        *,
        token: str,
        transport: Transport | None = None,
        state: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        env: Any = None,
    ) -> int:
        """Dispatch a Cloudflare Cron Trigger to all matching scheduled handlers.

        Accept a Cloudflare ScheduledController, a ScheduledEvent, or None. Return the
        count of executed handlers and let unhandled exceptions propagate.
        """
        event = ScheduledEvent.from_controller(controller)

        ctx = ScheduledContext(
            event=event,
            messenger=self._make_messenger(token, transport),
            stores=StateStores.bind(state, stores),
            env=env,
        )

        matching = [route for route in self._scheduled_routes if route.matches(event.cron)]

        for route in matching:
            await route.handler(ctx, event)

        return len(matching)

    async def set_webhook(
        self,
        url: str,
        *,
        token: str,
        secret_token: str | None = None,
        allowed_updates: Sequence[str] | None = None,
        drop_pending_updates: bool = False,
        transport: Transport | None = None,
    ) -> bool:
        return await register_webhook(
            url,
            token=token,
            secret_token=secret_token,
            allowed_updates=allowed_updates,
            drop_pending_updates=drop_pending_updates,
            transport=transport,
        )

    async def sync_commands(
        self,
        *,
        token: str,
        transport: Transport | None = None,
    ) -> bool:
        """Call setMyCommands with every registered command that has a description."""
        commands = [
            (route.name, route.description)
            for route in self._commands.values()
            if route.description
        ]

        return await publish_commands(commands, token=token, transport=transport)

    async def _dispatch_callback(self, ctx: Context, callback: Callback) -> bool:
        for route in self._callback_routes:
            params = route.pattern.match(callback.data)
            if params is None:
                continue

            matched_callback = callback.with_params(params)
            if not await eval_predicate(route.when, ctx, matched_callback):
                continue

            await route.handler(ctx, matched_callback)
            if self._auto_ack and not ctx.acked:
                await ctx.ack()

            return True

        return False

    async def _dispatch_message(self, ctx: Context, message: Message) -> bool:
        command = parse_command(message)
        if command is not None and self._command_matches_bot(command):
            route = self._commands.get(command.name)
            if route is not None:
                await route.handler(ctx, command)
                return True

        for message_route in self._message_routes:
            if not await eval_predicate(message_route.when, ctx, message):
                continue

            await message_route.handler(ctx, message)
            return True

        return False

    def _command_matches_bot(self, command: Command) -> bool:
        if command.mention is None or self._bot_username is None:
            return True

        return command.mention == self._bot_username

    def _make_messenger(self, token: str, transport: Transport | None) -> Messenger:
        api = TelegramAPI(token, transport or WorkersFetchTransport())
        return Messenger(api, default_parse_mode=self._parse_mode)


def _adapt_handler[C, E](
    handler: Callable[[C, E], Awaitable[Any]] | Callable[[C], Awaitable[Any]],
) -> Callable[[C, E], Awaitable[Any]]:
    params = inspect.signature(handler).parameters.values()
    has_varargs = any(p.kind is inspect.Parameter.VAR_POSITIONAL for p in params)
    positional = sum(
        p.kind in (inspect.Parameter.POSITIONAL_ONLY, inspect.Parameter.POSITIONAL_OR_KEYWORD)
        for p in params
    )

    if not has_varargs and positional == 0:
        raise ConfigurationError("Handler must accept at least one positional argument for ctx.")

    if has_varargs or positional >= 2:
        return cast(Callable[[C, E], Awaitable[Any]], handler)

    ctx_only = cast(Callable[[C], Awaitable[Any]], handler)

    @functools.wraps(ctx_only)
    async def _wrapped(ctx: C, event: E) -> Any:
        del event
        return await ctx_only(ctx)

    return _wrapped


def _normalize_crons(cron: object) -> frozenset[str]:
    if isinstance(cron, (bytes, bytearray)) or not isinstance(cron, (str, Iterable)):
        raise ConfigurationError(
            "Scheduled cron filter must be a string or an iterable of strings."
        )

    raw_items: tuple[object, ...] = (cron,) if isinstance(cron, str) else tuple(cron)
    if not raw_items:
        raise ConfigurationError("Scheduled cron filter must not be empty.")

    normalized: list[str] = []

    for item in raw_items:
        if not isinstance(item, str):
            raise ConfigurationError("Scheduled cron expressions must be strings.")

        cleaned = item.strip()
        if not cleaned:
            raise ConfigurationError("Scheduled cron expression must not be empty.")

        normalized.append(cleaned)

    return frozenset(normalized)
