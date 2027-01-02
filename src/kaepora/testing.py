from __future__ import annotations

from collections.abc import Iterable, Mapping
from dataclasses import dataclass, field
from typing import Any, Self

from .bot import Bot
from .models import ScheduledEvent
from .state import MemoryStateStore, StateStore
from .transport import MemoryTransport, RecordedCall

__all__ = [
    "CallbackAck",
    "SentMessage",
    "TestBot",
    "TurnResult",
]


@dataclass(frozen=True, slots=True)
class SentMessage:
    chat_id: int
    text: str
    parse_mode: str | None = None
    message_id: int | None = None
    reply_to_message_id: int | None = None
    disable_notification: bool = False
    reply_markup: Mapping[str, Any] | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @property
    def button_labels(self) -> tuple[str, ...]:
        return tuple(str(button["text"]) for button in _iter_inline_buttons(self.reply_markup))

    @property
    def button_callbacks(self) -> tuple[str, ...]:
        return tuple(
            str(button["callback_data"])
            for button in _iter_inline_buttons(self.reply_markup)
            if "callback_data" in button
        )

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> SentMessage:
        raw_markup = payload.get("reply_markup")
        markup = raw_markup if isinstance(raw_markup, Mapping) else None

        return cls(
            chat_id=int(payload.get("chat_id", 0)),
            text=str(payload.get("text", "")),
            parse_mode=payload.get("parse_mode"),
            message_id=payload.get("message_id"),
            reply_to_message_id=payload.get("reply_to_message_id"),
            disable_notification=bool(payload.get("disable_notification", False)),
            reply_markup=markup,
            raw=dict(payload),
        )


@dataclass(frozen=True, slots=True)
class CallbackAck:
    callback_query_id: str
    text: str | None = None
    alert: bool = False
    cache_time: int | None = None
    raw: dict[str, Any] = field(default_factory=dict, repr=False)

    @classmethod
    def from_payload(cls, payload: Mapping[str, Any]) -> CallbackAck:
        return cls(
            callback_query_id=str(payload.get("callback_query_id", "")),
            text=payload.get("text"),
            alert=bool(payload.get("show_alert", False)),
            cache_time=payload.get("cache_time"),
            raw=dict(payload),
        )


@dataclass(frozen=True, slots=True)
class TurnResult:
    """API calls captured during one TestBot interaction turn."""

    handled: bool
    calls: tuple[RecordedCall, ...]
    replies: tuple[SentMessage, ...]
    edits: tuple[SentMessage, ...]
    acks: tuple[CallbackAck, ...]

    def __bool__(self) -> bool:
        return self.handled

    @property
    def reply(self) -> SentMessage:
        """Return the last sendMessage from this turn, or raise AssertionError if none was sent."""
        if not self.replies:
            raise AssertionError("Expected a sendMessage call in this turn, but none was sent.")

        return self.replies[-1]

    @property
    def edit(self) -> SentMessage:
        """Return the last editMessageText from this turn, or raise AssertionError if none ran."""
        if not self.edits:
            raise AssertionError(
                "Expected an editMessageText call in this turn, but none was sent."
            )

        return self.edits[-1]

    @property
    def ack(self) -> CallbackAck:
        """Return the last answerCallbackQuery from this turn, or raise AssertionError."""
        if not self.acks:
            raise AssertionError(
                "Expected an answerCallbackQuery call in this turn, but none was sent."
            )

        return self.acks[-1]

    @classmethod
    def from_calls(cls, calls: Iterable[RecordedCall], *, handled: bool) -> Self:
        turn_calls = tuple(calls)

        return cls(
            handled=handled,
            calls=turn_calls,
            replies=tuple(
                SentMessage.from_payload(c.payload) for c in turn_calls if c.method == "sendMessage"
            ),
            edits=tuple(
                SentMessage.from_payload(c.payload)
                for c in turn_calls
                if c.method == "editMessageText"
            ),
            acks=tuple(
                CallbackAck.from_payload(c.payload)
                for c in turn_calls
                if c.method == "answerCallbackQuery"
            ),
        )


class TestBot:
    """In-memory runner backed by MemoryTransport and MemoryStateStore.

    Defaults to reraise=True so update handler exceptions surface directly in tests unless
    you pass reraise=False or register an on_error handler. Each send_*, click(), or
    run_scheduled() call returns a TurnResult with only the Telegram API calls from that
    turn.
    """

    def __init__(
        self,
        bot: Bot,
        *,
        token: str = "test-token",
        transport: MemoryTransport | None = None,
        state: StateStore | None = None,
        stores: Mapping[str, StateStore] | None = None,
        env: Any = None,
        allowed_chats: Iterable[int] | None = None,
        allowed_users: Iterable[int] | None = None,
        reraise: bool = True,
    ) -> None:
        self.bot = bot
        self.token = token
        self.transport = transport if transport is not None else MemoryTransport()
        self.state = state if state is not None else MemoryStateStore()
        self.stores = dict(stores) if stores is not None else {}
        self.env = env
        self.allowed_chats = frozenset(allowed_chats) if allowed_chats is not None else None
        self.allowed_users = frozenset(allowed_users) if allowed_users is not None else None
        self.reraise = reraise
        self._update_seq = 1
        self._message_seq = 100

    @property
    def calls(self) -> list[RecordedCall]:
        return self.transport.calls

    @property
    def replies(self) -> list[SentMessage]:
        return [
            SentMessage.from_payload(c.payload) for c in self.calls if c.method == "sendMessage"
        ]

    @property
    def edits(self) -> list[SentMessage]:
        return [
            SentMessage.from_payload(c.payload) for c in self.calls if c.method == "editMessageText"
        ]

    @property
    def acks(self) -> list[CallbackAck]:
        return [
            CallbackAck.from_payload(c.payload)
            for c in self.calls
            if c.method == "answerCallbackQuery"
        ]

    def clear_calls(self) -> None:
        self.transport.clear()

    async def send_command(
        self,
        text: str,
        *,
        chat_id: int = 1,
        user_id: int = 1,
        chat_type: str = "private",
        first_name: str = "Test",
        username: str | None = "tester",
    ) -> TurnResult:
        command_text = text if text.startswith("/") else f"/{text}"

        return await self.send_message(
            command_text,
            chat_id=chat_id,
            user_id=user_id,
            chat_type=chat_type,
            first_name=first_name,
            username=username,
        )

    async def send_message(
        self,
        text: str | None = None,
        *,
        chat_id: int = 1,
        user_id: int = 1,
        chat_type: str = "private",
        first_name: str = "Test",
        username: str | None = "tester",
        photo: bool = False,
        document: bool = False,
        voice: bool = False,
        caption: str | None = None,
    ) -> TurnResult:
        message: dict[str, Any] = {
            "message_id": self._next_message_id(),
            "chat": {"id": chat_id, "type": chat_type},
            "from": {
                "id": user_id,
                "is_bot": False,
                "first_name": first_name,
                "username": username,
            },
        }

        if text is not None:
            message["text"] = text

        if caption is not None:
            message["caption"] = caption

        if photo:
            message["photo"] = [{"file_id": "photo-1", "width": 100, "height": 100}]

        if document:
            message["document"] = {"file_id": "doc-1", "file_name": "file.txt"}

        if voice:
            message["voice"] = {"file_id": "voice-1", "duration": 3}

        return await self.send_update({"message": message})

    async def click(
        self,
        data: str,
        *,
        chat_id: int = 1,
        user_id: int = 1,
        message_id: int = 100,
        callback_id: str = "cbq-1",
        chat_type: str = "private",
        first_name: str = "Test",
        username: str | None = "tester",
    ) -> TurnResult:
        update = {
            "callback_query": {
                "id": callback_id,
                "data": data,
                "from": {
                    "id": user_id,
                    "is_bot": False,
                    "first_name": first_name,
                    "username": username,
                },
                "message": {
                    "message_id": message_id,
                    "chat": {"id": chat_id, "type": chat_type},
                    "text": "",
                },
            }
        }

        return await self.send_update(update)

    async def send_update(self, raw_update: Mapping[str, Any]) -> TurnResult:
        update = {"update_id": self._next_update_id(), **raw_update}
        start_index = len(self.transport.calls)

        handled = await self.bot.handle_update(
            update,
            token=self.token,
            transport=self.transport,
            state=self.state,
            stores=self.stores,
            env=self.env,
            allowed_chats=self.allowed_chats,
            allowed_users=self.allowed_users,
            reraise=self.reraise,
        )

        return TurnResult.from_calls(self.transport.calls[start_index:], handled=handled)

    async def run_scheduled(
        self,
        cron: str | None = None,
        *,
        scheduled_time: int | None = None,
        controller: Any = None,
    ) -> TurnResult:
        """Run matching scheduled handlers and return a TurnResult for this trigger.

        Defaults cron to "* * * * *" when controller is omitted, or reads cron and
        scheduled_time from controller unless explicitly overridden.
        """
        if controller is not None:
            parsed = ScheduledEvent.from_controller(controller)

            event = ScheduledEvent(
                cron=cron if cron is not None else parsed.cron,
                scheduled_time=(
                    scheduled_time if scheduled_time is not None else parsed.scheduled_time
                ),
                controller=parsed.controller,
            )
        else:
            event = ScheduledEvent(
                cron="* * * * *" if cron is None else cron,
                scheduled_time=scheduled_time,
                controller=None,
            )

        start_index = len(self.transport.calls)

        executed = await self.bot.handle_scheduled(
            event,
            token=self.token,
            transport=self.transport,
            state=self.state,
            stores=self.stores,
            env=self.env,
        )

        return TurnResult.from_calls(self.transport.calls[start_index:], handled=executed > 0)

    def _next_update_id(self) -> int:
        current = self._update_seq
        self._update_seq += 1
        return current

    def _next_message_id(self) -> int:
        current = self._message_seq
        self._message_seq += 1
        return current


def _iter_inline_buttons(reply_markup: Mapping[str, Any] | None) -> list[Mapping[str, Any]]:
    if reply_markup is None:
        return []

    rows = reply_markup.get("inline_keyboard")
    if not isinstance(rows, list):
        return []

    buttons: list[Mapping[str, Any]] = []

    for row in rows:
        if not isinstance(row, list):
            continue

        for item in row:
            if isinstance(item, Mapping):
                buttons.append(item)

    return buttons
