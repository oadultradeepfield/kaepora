from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._fp import option, unwrap_or_raise
from .errors import KaeporaError
from .keyboard import KeyboardInput
from .messenger import DEFAULT_PARSE_MODE, Messenger
from .models import Chat, ParseMode, ScheduledEvent, Update, User
from .state import ScopedState, Session, StateScope, StateStores

__all__ = ["Context", "ScheduledContext"]


class Context:
    """Per-update interaction and dependency container passed to every handler.

    Composes Update, Messenger, and StateStores so handlers do not pass chat IDs,
    message IDs, or credentials manually.
    """

    def __init__(
        self,
        *,
        update: Update,
        messenger: Messenger,
        stores: StateStores | None = None,
        env: Any = None,
    ) -> None:
        self.update = update
        self.messenger = messenger
        self.env = env
        self._stores = stores if stores is not None else StateStores()
        self._acked = False

    @property
    def chat(self) -> Chat | None:
        return self.update.chat

    @property
    def chat_id(self) -> int | None:
        return self.update.chat_id

    @property
    def user(self) -> User | None:
        return self.update.user

    @property
    def user_id(self) -> int | None:
        return self.update.user_id

    @property
    def message_id(self) -> int | None:
        return self.update.message_id

    @property
    def acked(self) -> bool:
        return self._acked

    @property
    def state(self) -> ScopedState:
        """Return the primary scoped state store, or raise StateError if unconfigured."""
        return self._stores.state

    def store(self, name: str) -> ScopedState:
        """Return a named scoped store, or raise StateError if it is not registered."""
        return self._stores.store(name)

    def session(
        self,
        key: str = "__session__",
        *,
        store: str | None = None,
        scope: StateScope | None = None,
        max_history: int = 10,
        ttl: int | None = None,
    ) -> Session:
        target_state = option(store).map(self.store).unwrap_or_else(lambda: self.state)

        return Session(
            target_state,
            key=key,
            scope=scope,
            max_history=max_history,
            ttl=ttl,
        )

    async def reply(
        self,
        text: str,
        *,
        buttons: KeyboardInput | None = None,
        parse_mode: ParseMode | str | None = DEFAULT_PARSE_MODE,
        reply_to_message_id: int | None = None,
        disable_notification: bool = False,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Send a message to the current chat."""
        return await self.messenger.send(
            self._require_chat_id("reply"),
            text,
            buttons=buttons,
            parse_mode=parse_mode,
            reply_to_message_id=reply_to_message_id,
            disable_notification=disable_notification,
            extra=extra,
        )

    async def edit(
        self,
        text: str,
        *,
        message_id: int | None = None,
        buttons: KeyboardInput | None = None,
        parse_mode: ParseMode | str | None = DEFAULT_PARSE_MODE,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Edit message_id or the current update's message."""
        return await self.messenger.edit(
            self._require_chat_id("edit"),
            self._require_message_id("edit", message_id),
            text,
            buttons=buttons,
            parse_mode=parse_mode,
            extra=extra,
        )

    async def delete(self, *, message_id: int | None = None) -> bool:
        return await self.messenger.delete(
            self._require_chat_id("delete"),
            self._require_message_id("delete", message_id),
        )

    async def ack(
        self,
        text: str | None = None,
        *,
        alert: bool = False,
        cache_time: int | None = None,
    ) -> bool:
        """Answer the active callback query and mark it acknowledged to skip auto-ack.

        Raise KaeporaError when called outside a callback handler.
        """
        callback = unwrap_or_raise(
            option(self.update.callback).ok_or_else(
                lambda: KaeporaError(
                    "ctx.ack() can only be called inside a callback query handler."
                )
            )
        )

        result = await self.messenger.ack(
            callback.id,
            text,
            alert=alert,
            cache_time=cache_time,
        )

        self._acked = True
        return result

    async def typing(self, *, action: str = "typing") -> bool:
        return await self.messenger.typing(self._require_chat_id("typing"), action=action)

    def _require_chat_id(self, action_name: str) -> int:
        return unwrap_or_raise(
            option(self.chat_id).ok_or_else(
                lambda: KaeporaError(
                    f"Cannot call ctx.{action_name}(): update has no associated chat_id."
                )
            )
        )

    def _require_message_id(
        self,
        action_name: str,
        explicit_id: int | None,
    ) -> int:
        return unwrap_or_raise(
            option(explicit_id)
            .or_else(lambda: option(self.message_id))
            .ok_or_else(
                lambda: KaeporaError(
                    f"Cannot {action_name} message: no message_id on update and none provided."
                )
            )
        )


class ScheduledContext:
    """Execution container for Cloudflare Cron Trigger runs.

    Composes ScheduledEvent, Messenger, and StateStores without requiring an incoming
    Telegram update. Send messages via ctx.messenger and access KV state via ctx.state
    or ctx.store(name) (using .for_chat() / .for_user() for scoped keys).
    """

    def __init__(
        self,
        *,
        event: ScheduledEvent,
        messenger: Messenger,
        stores: StateStores | None = None,
        env: Any = None,
    ) -> None:
        self.event = event
        self.messenger = messenger
        self.env = env
        self._stores = stores if stores is not None else StateStores()

    @property
    def cron(self) -> str:
        return self.event.cron

    @property
    def scheduled_time(self) -> int | None:
        return self.event.scheduled_time

    @property
    def controller(self) -> Any:
        return self.event.controller

    @property
    def state(self) -> ScopedState:
        """Return the primary unbound state store, or raise StateError if unconfigured."""
        return self._stores.state

    def store(self, name: str) -> ScopedState:
        """Return a named unbound store, or raise StateError if it is not registered."""
        return self._stores.store(name)
