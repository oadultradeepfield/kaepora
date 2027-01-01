from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from typing import Any, Protocol

__all__ = [
    "Transport",
    "TransportResponse",
]


@dataclass(frozen=True, slots=True)
class TransportResponse:
    status: int
    body: str


class Transport(Protocol):
    async def post_json(
        self,
        url: str,
        payload: Mapping[str, Any],
    ) -> TransportResponse: ...
