from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from .errors import StateError, TelegramSDKError
from .keyboard import KeyboardInput, normalize_reply_markup
from .models import Chat, ParseMode, Update, User
from .state import Flow, ScopedState, StateScope, StateStore
from .transport import TelegramAPI

__all__ = ["Context"]

_DEFAULT_PARSE_MODE: Any = object()


class Context:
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
            ScopedState(state_store, chat_id=update.chat_id, user_id=update.user_id)
            if state_store is not None
            else None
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
    def state(self) -> ScopedState:
        if self._state is None:
            raise StateError(
                "No primary state store configured. Pass state=... when handling "
                "updates to use ctx.state."
            )

        return self._state

    def store(self, name: str) -> ScopedState:
        scoped = self._stores.get(name)
        if scoped is None:
            raise StateError(
                f"Named store {name!r} is not configured. "
                "Register it via stores={...}."
            )

        return scoped

    def flow(
        self,
        key: str = "__flow__",
        *,
        store: str | None = None,
        scope: StateScope | None = None,
        max_history: int = 10,
        ttl: int | None = None,
    ) -> Flow:
        target_state = self.state if store is None else self.store(store)

        return Flow(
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
        """Pass parse_mode=None to disable the default parse mode."""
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
        chat_id = self._require_chat_id("edit")
        target_message_id = message_id if message_id is not None else self.message_id

        if target_message_id is None:
            raise TelegramSDKError(
                "Cannot edit message: no message_id on update and none provided."
            )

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
        target_message_id = message_id if message_id is not None else self.message_id

        if target_message_id is None:
            raise TelegramSDKError(
                "Cannot delete message: no message_id on update and none provided."
            )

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
        callback = self.update.callback
        if callback is None:
            raise TelegramSDKError(
                "ctx.ack() can only be called inside a callback query handler."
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
        if self.chat_id is None:
            raise TelegramSDKError(
                f"Cannot call ctx.{action_name}(): update has no associated chat_id."
            )

        return self.chat_id

    def _resolve_parse_mode(
        self,
        parse_mode: ParseMode | str | None,
    ) -> str | None:
        selected = (
            self._default_parse_mode
            if parse_mode is _DEFAULT_PARSE_MODE
            else parse_mode
        )

        if selected is None:
            return None

        return str(selected)
