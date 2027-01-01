from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from enum import StrEnum
from typing import Any, Self

__all__ = ["Chat", "ParseMode", "User"]


class ParseMode(StrEnum):
    HTML = "HTML"
    MARKDOWN_V2 = "MarkdownV2"


@dataclass(frozen=True, slots=True)
class User:
    id: int
    first_name: str
    last_name: str | None = None
    username: str | None = None
    is_bot: bool = False
    language_code: str | None = None

    @property
    def full_name(self) -> str:
        if self.last_name:
            return f"{self.first_name} {self.last_name}"

        return self.first_name

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            id=int(data["id"]),
            first_name=str(data.get("first_name", "")),
            last_name=data.get("last_name"),
            username=data.get("username"),
            is_bot=bool(data.get("is_bot", False)),
            language_code=data.get("language_code"),
        )


@dataclass(frozen=True, slots=True)
class Chat:
    id: int
    type: str
    title: str | None = None
    username: str | None = None

    @classmethod
    def from_dict(cls, data: Mapping[str, Any]) -> Self:
        return cls(
            id=int(data["id"]),
            type=str(data.get("type", "private")),
            title=data.get("title"),
            username=data.get("username"),
        )
