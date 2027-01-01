from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Self

from .entities import Chat, User

__all__ = ["Callback", "Command", "Message", "Update"]


@dataclass(frozen=True, slots=True)
class Message:
    message_id: int
    chat: Chat
    user: User | None = None
    text: str | None = None
    caption: str | None = None
    reply_to: Message | None = None
    has_photo: bool = False
    has_document: bool = False
    has_voice: bool = False
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @property
    def content(self) -> str | None:
        return self.text if self.text is not None else self.caption

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        sender_raw = data.get("from")
        reply_raw = data.get("reply_to_message")

        user = User.from_dict(sender_raw) if isinstance(sender_raw, Mapping) else None
        reply_to = cls.from_dict(reply_raw) if isinstance(reply_raw, Mapping) else None

        return cls(
            message_id=int(data["message_id"]),
            chat=Chat.from_dict(data["chat"]),
            user=user,
            text=data.get("text"),
            caption=data.get("caption"),
            reply_to=reply_to,
            has_photo=bool(data.get("photo")),
            has_document=bool(data.get("document")),
            has_voice=bool(data.get("voice")),
            raw=dict(data),
        )


@dataclass(frozen=True, slots=True)
class Command:
    name: str
    args: tuple[str, ...]
    raw_args: str
    message: Message
    mention: str | None = None

    def arg(self, index: int, default: str | None = None) -> str | None:
        if -len(self.args) <= index < len(self.args):
            return self.args[index]

        return default


@dataclass(frozen=True, slots=True)
class Callback:
    id: str
    data: str
    user: User
    params: Mapping[str, str] = field(default_factory=dict)
    message: Message | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    def with_params(self, params: Mapping[str, str]) -> Callback:
        return Callback(
            id=self.id,
            data=self.data,
            user=self.user,
            params=dict(params),
            message=self.message,
            raw=self.raw,
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        message_raw = data.get("message")

        message = (
            Message.from_dict(message_raw)
            if isinstance(message_raw, Mapping) and "chat" in message_raw
            else None
        )

        return cls(
            id=str(data["id"]),
            data=str(data.get("data", "")),
            user=User.from_dict(data["from"]),
            message=message,
            raw=dict(data),
        )


@dataclass(frozen=True, slots=True)
class Update:
    update_id: int
    message: Message | None = None
    callback: Callback | None = None
    raw: Mapping[str, Any] = field(default_factory=dict, repr=False)

    @property
    def chat(self) -> Chat | None:
        if self.message is not None:
            return self.message.chat

        if self.callback is not None and self.callback.message is not None:
            return self.callback.message.chat

        return None

    @property
    def chat_id(self) -> int | None:
        chat = self.chat
        return chat.id if chat is not None else None

    @property
    def user(self) -> User | None:
        if self.callback is not None:
            return self.callback.user

        if self.message is not None:
            return self.message.user

        return None

    @property
    def user_id(self) -> int | None:
        user = self.user
        return user.id if user is not None else None

    @property
    def message_id(self) -> int | None:
        if self.message is not None:
            return self.message.message_id

        if self.callback is not None and self.callback.message is not None:
            return self.callback.message.message_id

        return None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        message_raw = data.get("message") or data.get("edited_message")
        callback_raw = data.get("callback_query")

        return cls(
            update_id=int(data.get("update_id", 0)),
            message=(
                Message.from_dict(message_raw)
                if isinstance(message_raw, Mapping)
                else None
            ),
            callback=(
                Callback.from_dict(callback_raw)
                if isinstance(callback_raw, Mapping)
                else None
            ),
            raw=dict(data),
        )
