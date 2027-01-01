from __future__ import annotations

from collections.abc import Iterable, Mapping
from typing import Any

from .bot import Bot
from .state import MemoryStateStore, StateStore
from .transport import MemoryTransport, RecordedCall

__all__ = ["TestBot"]


class TestBot:
    """In-memory runner backed by MemoryTransport and MemoryStateStore.

    Defaults to reraise=True so handler exceptions surface directly in tests unless you
    pass reraise=False or register an on_error handler.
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
    def replies(self) -> list[dict[str, Any]]:
        return [c.payload for c in self.calls if c.method == "sendMessage"]

    @property
    def edits(self) -> list[dict[str, Any]]:
        return [c.payload for c in self.calls if c.method == "editMessageText"]

    @property
    def acks(self) -> list[dict[str, Any]]:
        return [c.payload for c in self.calls if c.method == "answerCallbackQuery"]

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
    ) -> bool:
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
    ) -> bool:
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
    ) -> bool:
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

    async def send_update(self, raw_update: Mapping[str, Any]) -> bool:
        update = {"update_id": self._next_update_id(), **raw_update}

        return await self.bot.handle_update(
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

    def _next_update_id(self) -> int:
        current = self._update_seq
        self._update_seq += 1
        return current

    def _next_message_id(self) -> int:
        current = self._message_seq
        self._message_seq += 1
        return current
