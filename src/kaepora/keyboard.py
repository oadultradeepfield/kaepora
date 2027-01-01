from __future__ import annotations

import html
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any, Self

from .errors import CallbackDataError

__all__ = [
    "MAX_CALLBACK_DATA_BYTES",
    "Button",
    "ButtonSpec",
    "InlineKeyboard",
    "KeyboardInput",
    "escape_html",
    "normalize_reply_markup",
]

MAX_CALLBACK_DATA_BYTES = 64


@dataclass(frozen=True, slots=True)
class Button:
    """Inline keyboard button with either callback_data or url.

    Raise ValueError if text is empty or if both or neither of callback_data and url are
    set. Raise CallbackDataError if callback_data exceeds Telegram's 64-byte UTF-8 limit.
    """

    text: str
    callback_data: str | None = None
    url: str | None = None

    def __post_init__(self) -> None:
        if not self.text:
            raise ValueError("Button text must not be empty.")

        has_callback = self.callback_data is not None
        has_url = self.url is not None
        if has_callback == has_url:
            raise ValueError("Button requires exactly one of callback_data or url.")

        if self.callback_data is not None:
            encoded_len = len(self.callback_data.encode("utf-8"))
            if encoded_len == 0:
                raise CallbackDataError("Button callback_data must not be empty.")

            if encoded_len > MAX_CALLBACK_DATA_BYTES:
                raise CallbackDataError(
                    f"callback_data {self.callback_data!r} is {encoded_len} "
                    f"UTF-8 bytes (Telegram limit is {MAX_CALLBACK_DATA_BYTES})."
                )

    @classmethod
    def callback(cls, text: str, data: str) -> Self:
        return cls(text=text, callback_data=data)

    @classmethod
    def link(cls, text: str, url: str) -> Self:
        return cls(text=text, url=url)

    def to_dict(self) -> dict[str, str]:
        if self.callback_data is not None:
            return {"text": self.text, "callback_data": self.callback_data}

        assert self.url is not None
        return {"text": self.text, "url": self.url}


type ButtonSpec = Button | tuple[str, str]
type KeyboardInput = InlineKeyboard | Sequence[Sequence[ButtonSpec]]


class InlineKeyboard:
    def __init__(self) -> None:
        self._rows: list[list[Button]] = []

    def row(self, *buttons: ButtonSpec) -> Self:
        if not buttons:
            return self

        self._rows.append([_coerce_button(spec) for spec in buttons])
        return self

    def to_reply_markup(self) -> dict[str, Any]:
        return {
            "inline_keyboard": [[button.to_dict() for button in row] for row in self._rows if row]
        }


def normalize_reply_markup(buttons: KeyboardInput | None) -> dict[str, Any] | None:
    """Convert an InlineKeyboard or rows of Button and (label, data) tuples to markup.

    Drops empty rows.
    """
    if buttons is None:
        return None

    if isinstance(buttons, InlineKeyboard):
        return buttons.to_reply_markup()

    rows = [[_coerce_button(spec).to_dict() for spec in row] for row in buttons if row]
    return {"inline_keyboard": rows}


def escape_html(text: str) -> str:
    return html.escape(text, quote=True)


def _coerce_button(spec: ButtonSpec) -> Button:
    if isinstance(spec, Button):
        return spec

    label, callback_data = spec
    return Button.callback(label, callback_data)
