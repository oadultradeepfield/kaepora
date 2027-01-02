from __future__ import annotations

from collections.abc import Mapping
from typing import Any

from ._fp import option
from .keyboard import KeyboardInput, normalize_reply_markup
from .models import ParseMode
from .transport import TelegramAPI

__all__ = ["Messenger"]

DEFAULT_PARSE_MODE: Any = object()


class Messenger:
    """High-level Telegram Bot API client bound to a TelegramAPI and default parse mode."""

    def __init__(
        self,
        api: TelegramAPI,
        *,
        default_parse_mode: ParseMode | str | None = ParseMode.HTML,
    ) -> None:
        self._api = api
        self._default_parse_mode = default_parse_mode

    def __repr__(self) -> str:
        return f"Messenger(api={self._api!r}, default_parse_mode={self._default_parse_mode!r})"

    async def call(
        self,
        method: str,
        payload: Mapping[str, Any] | None = None,
    ) -> Any:
        """Invoke any Telegram Bot API method directly."""
        return await self._api.call(method, payload)

    async def send(
        self,
        chat_id: int,
        text: str,
        *,
        buttons: KeyboardInput | None = None,
        parse_mode: ParseMode | str | None = DEFAULT_PARSE_MODE,
        reply_to_message_id: int | None = None,
        disable_notification: bool = False,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Send a message to chat_id. Pass parse_mode=None to disable the default parse mode."""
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

        return await self._api.call("sendMessage", payload)

    async def edit(
        self,
        chat_id: int,
        message_id: int,
        text: str,
        *,
        buttons: KeyboardInput | None = None,
        parse_mode: ParseMode | str | None = DEFAULT_PARSE_MODE,
        extra: Mapping[str, Any] | None = None,
    ) -> Any:
        """Edit an existing message in chat_id."""
        payload: dict[str, Any] = {
            "chat_id": chat_id,
            "message_id": message_id,
            "text": text,
            "parse_mode": self._resolve_parse_mode(parse_mode),
            "reply_markup": normalize_reply_markup(buttons),
        }

        if extra:
            payload.update(extra)

        return await self._api.call("editMessageText", payload)

    async def delete(self, chat_id: int, message_id: int) -> bool:
        """Delete a message in chat_id."""
        result = await self._api.call(
            "deleteMessage",
            {"chat_id": chat_id, "message_id": message_id},
        )

        return bool(result)

    async def ack(
        self,
        callback_query_id: str,
        text: str | None = None,
        *,
        alert: bool = False,
        cache_time: int | None = None,
    ) -> bool:
        """Answer a callback query by ID."""
        result = await self._api.call(
            "answerCallbackQuery",
            {
                "callback_query_id": callback_query_id,
                "text": text,
                "show_alert": True if alert else None,
                "cache_time": cache_time,
            },
        )

        return bool(result)

    async def typing(self, chat_id: int, *, action: str = "typing") -> bool:
        """Send a chat action (default 'typing') to chat_id."""
        result = await self._api.call(
            "sendChatAction",
            {"chat_id": chat_id, "action": action},
        )

        return bool(result)

    def _resolve_parse_mode(self, parse_mode: ParseMode | str | None) -> str | None:
        selected = self._default_parse_mode if parse_mode is DEFAULT_PARSE_MODE else parse_mode
        return option(selected).map(str).to_nullable()
