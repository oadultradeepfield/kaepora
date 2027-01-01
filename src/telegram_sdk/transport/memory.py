from __future__ import annotations

import json
from collections.abc import Callable, Mapping
from dataclasses import dataclass
from typing import Any

from .base import TransportResponse

__all__ = ["MemoryTransport", "RecordedCall", "ResponseHandler"]

type ResponseHandler = Callable[[str, Mapping[str, Any]], Mapping[str, Any]]


@dataclass(frozen=True, slots=True)
class RecordedCall:
    method: str
    url: str
    payload: dict[str, Any]


class MemoryTransport:
    def __init__(self, responder: ResponseHandler | None = None) -> None:
        self._responder = responder
        self._next_message_id = 1
        self.calls: list[RecordedCall] = []

    async def post_json(
        self,
        url: str,
        payload: Mapping[str, Any],
    ) -> TransportResponse:
        method = url.rsplit("/", maxsplit=1)[-1]
        copied_payload = dict(payload)
        self.calls.append(RecordedCall(method=method, url=url, payload=copied_payload))

        if self._responder is not None:
            body_obj = dict(self._responder(method, copied_payload))
            status = int(body_obj.pop("_status", 200))
            return TransportResponse(status=status, body=json.dumps(body_obj))

        result: Any
        if method in {"sendMessage", "editMessageText"}:
            message_id = self._next_message_id
            self._next_message_id += 1

            result = {
                "message_id": message_id,
                "chat": {"id": copied_payload.get("chat_id", 0), "type": "private"},
                "text": copied_payload.get("text", ""),
            }
        else:
            result = True

        return TransportResponse(
            status=200,
            body=json.dumps({"ok": True, "result": result}),
        )

    def clear(self) -> None:
        self.calls.clear()
