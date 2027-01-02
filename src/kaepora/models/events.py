from __future__ import annotations

import math
from collections.abc import Mapping
from dataclasses import dataclass, field
from typing import Any, Self, overload

from .._fp import NOTHING, Option, Some, option
from .entities import Chat, User

__all__ = ["Callback", "Command", "Message", "ScheduledEvent", "Update"]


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
        return option(self.text).or_else(lambda: option(self.caption)).to_nullable()

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        reply_to = _mapping(data, "reply_to_message").map(cls.from_dict).to_nullable()

        return cls(
            message_id=int(data["message_id"]),
            chat=Chat.from_dict(data["chat"]),
            user=_mapping(data, "from").map(User.from_dict).to_nullable(),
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

    @overload
    def arg(self, index: int) -> str | None: ...

    @overload
    def arg[D](self, index: int, default: D) -> str | D: ...

    def arg(self, index: int, default: Any = None) -> Any:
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
        message = (
            _mapping(data, "message")
            .filter(lambda m: "chat" in m)
            .map(Message.from_dict)
            .to_nullable()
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
        return (
            option(self.message)
            .or_else(
                lambda: option(self.callback).and_then(lambda callback: option(callback.message))
            )
            .map(lambda message: message.chat)
            .to_nullable()
        )

    @property
    def chat_id(self) -> int | None:
        return option(self.chat).map(lambda chat: chat.id).to_nullable()

    @property
    def user(self) -> User | None:
        return (
            option(self.callback)
            .map(lambda callback: callback.user)
            .or_else(lambda: option(self.message).and_then(lambda message: option(message.user)))
            .to_nullable()
        )

    @property
    def user_id(self) -> int | None:
        return option(self.user).map(lambda user: user.id).to_nullable()

    @property
    def message_id(self) -> int | None:
        return (
            option(self.message)
            .or_else(
                lambda: option(self.callback).and_then(lambda callback: option(callback.message))
            )
            .map(lambda message: message.message_id)
            .to_nullable()
        )

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        message = (
            _mapping(data, "message")
            .or_else(lambda: _mapping(data, "edited_message"))
            .map(Message.from_dict)
            .to_nullable()
        )

        callback = _mapping(data, "callback_query").map(Callback.from_dict).to_nullable()

        return cls(
            update_id=int(data.get("update_id", 0)),
            message=message,
            callback=callback,
            raw=dict(data),
        )


@dataclass(frozen=True, slots=True)
class ScheduledEvent:
    cron: str
    scheduled_time: int | None = None
    controller: Any = field(default=None, repr=False)

    def __post_init__(self) -> None:
        object.__setattr__(self, "cron", self.cron.strip())

    @classmethod
    def from_controller(cls, controller: Any) -> Self:
        if isinstance(controller, cls):
            return controller

        if controller is None:
            return cls(cron="")

        cron = (
            option(getattr(controller, "cron", None))
            .map(lambda raw: str(raw).strip())
            .unwrap_or("")
        )

        scheduled_time = (
            _parse_scheduled_time(getattr(controller, "scheduledTime", None))
            .or_else(lambda: _parse_scheduled_time(getattr(controller, "scheduled_time", None)))
            .to_nullable()
        )

        return cls(
            cron=cron,
            scheduled_time=scheduled_time,
            controller=controller,
        )


def _mapping(data: Mapping[str, Any], key: str) -> Option[Mapping[str, Any]]:
    value = data.get(key)
    return Some(value) if isinstance(value, Mapping) else NOTHING


def _parse_scheduled_time(raw: Any) -> Option[int]:
    if isinstance(raw, bool) or not isinstance(raw, (int, float)):
        return NOTHING

    if not math.isfinite(raw):
        return NOTHING

    return Some(int(raw))
