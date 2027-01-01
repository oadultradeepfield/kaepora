from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .errors import StateError, TelegramSDKError
from .fp import Option, option, unwrap_or_raise
from .keyboard import KeyboardInput, normalize_reply_markup
from .models import Chat, ParseMode, Update, User
from .state import ScopedState, Session, StateScope, StateStore
from .transport import TelegramAPI

__all__ = ["Context"]

_DEFAULT_PARSE_MODE: Any = object()


class Context:
    """Per-update interaction and dependency container passed to every handler.

    Binds the update's chat_id, message_id, TelegramAPI client, scoped KV stores, and
    Cloudflare env so handlers do not pass IDs or credentials manually.
    """

    def __init__(
        self,
        *,
        update: Update,
        api: TelegramAPI,
        default_parse_mode: ParseMode | str | None = ParseMode.HTML,
        state_store: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        env: Any = None,
    ) -> None:
        self.update = update
        self.api = api
        self.env = env
        self._default_parse_mode = default_parse_mode

        self._state = (
            option(state_store)
            .map(
                lambda store: ScopedState(
                    store,
                    chat_id=update.chat_id,
                    user_id=update.user_id,
                )
            )
            .to_nullable()
        )

        self._stores: dict[str, ScopedState] = {
            name: ScopedState(
                store_impl,
                chat_id=update.chat_id,
                user_id=update.user_id,
            )
            for name, store_impl in (stores or {}).items()
        }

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
    def state_opt(self) -> Option[ScopedState]:
        return option(self._state)

    @property
    def state(self) -> ScopedState:
        """Return the primary scoped state store, or raise StateError if unconfigured.

        Use state_opt when state storage is optional.
        """
        return unwrap_or_raise(
            self.state_opt.ok_or_else(
                lambda: StateError(
                    "No primary state store configured. Pass state=... when handling "
                    "updates to use ctx.state."
                )
            )
        )

    def store_opt(self, name: str) -> Option[ScopedState]:
        return option(self._stores.get(name))

    def store(self, name: str) -> ScopedState:
        """Return a named scoped store, or raise StateError if it is not registered.

        Use store_opt when the store is optional.
        """
        return unwrap_or_raise(
            self.store_opt(name).ok_or_else(
                lambda: StateError(
                    f"Named store {name!r} is not configured. Register it via stores={{...}}."
                )
            )
        )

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
        parse_mode: ParseMode | str | None = _DEFAULT_PARSE_MODE,
        reply_to_message_id: int | None = None,
        disable_notification: bool = False,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Send a message to the current chat.

        Pass parse_mode=None to disable the bot's default parse mode. Raise
        TelegramSDKError when the update has no chat_id, such as an inline callback.
        """
        chat_id = self._require_chat_id("reply")

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "text": text,
            "parse_mode": self._resolve_parse_mode(parse_mode),
            "reply_markup": normalize_reply_markup(buttons),
            "reply_to_message_id": reply_to_message_id,
            "disable_notification": True if disable_notification else None,
        }

        if extra:
            payload.update(extra)

        return await self.api.call("sendMessage", payload)

    async def edit(
        self,
        text: str,
        *,
        message_id: int | None = None,
        buttons: KeyboardInput | None = None,
        parse_mode: ParseMode | str | None = _DEFAULT_PARSE_MODE,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Edit message_id or the current update's message.

        Pass parse_mode=None to disable the default parse mode. Raise TelegramSDKError
        when no chat_id or message_id is available.
        """
        chat_id = self._require_chat_id("edit")
        target_message_id = self._require_message_id("edit", message_id)

        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": target_message_id,
            "text": text,
            "parse_mode": self._resolve_parse_mode(parse_mode),
            "reply_markup": normalize_reply_markup(buttons),
        }

        if extra:
            payload.update(extra)

        return await self.api.call("editMessageText", payload)

    async def delete(self, *, message_id: int | None = None) -> bool:
        chat_id = self._require_chat_id("delete")
        target_message_id = self._require_message_id("delete", message_id)

        result = await self.api.call(
            "deleteMessage",
            {"chat_id": chat_id, "message_id": target_message_id},
        )

        return bool(result)

    async def ack(
        self,
        text: str | None = None,
        *,
        alert: bool = False,
        cache_time: int | None = None,
    ) -> bool:
        """Answer the active callback query and mark it acknowledged to skip auto-ack.

        Raise TelegramSDKError when called outside a callback handler.
        """
        callback = unwrap_or_raise(
            option(self.update.callback).ok_or_else(
                lambda: TelegramSDKError(
                    "ctx.ack() can only be called inside a callback query handler."
                )
            )
        )

        result = await self.api.call(
            "answerCallbackQuery",
            {
                "callback_query_id": callback.id,
                "text": text,
                "show_alert": True if alert else None,
                "cache_time": cache_time,
            },
        )

        self._acked = True
        return bool(result)

    async def typing(self, *, action: str = "typing") -> bool:
        chat_id = self._require_chat_id("typing")

        result = await self.api.call(
            "sendChatAction",
            {"chat_id": chat_id, "action": action},
        )

        return bool(result)

    def _require_chat_id(self, action_name: str) -> int:
        return unwrap_or_raise(
            option(self.chat_id).ok_or_else(
                lambda: TelegramSDKError(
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
                lambda: TelegramSDKError(
                    f"Cannot {action_name} message: no message_id on update and none provided."
                )
            )
        )

    def _resolve_parse_mode(
        self,
        parse_mode: ParseMode | str | None,
    ) -> str | None:
        selected = self._default_parse_mode if parse_mode is _DEFAULT_PARSE_MODE else parse_mode

        return option(selected).map(str).to_nullable()
