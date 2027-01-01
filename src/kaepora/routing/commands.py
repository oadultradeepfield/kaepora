from __future__ import annotations

import re

from ..errors import ConfigurationError
from ..models import Command, Message

__all__ = ["normalize_command_name", "parse_command"]

_COMMAND_TOKEN_RE = re.compile(r"^/([A-Za-z0-9_]{1,32})(?:@([A-Za-z0-9_]+))?$")


def normalize_command_name(name: str) -> str:
    cleaned = name.strip()
    if cleaned.startswith("/"):
        cleaned = cleaned[1:]

    if not cleaned or not re.fullmatch(r"[A-Za-z0-9_]{1,32}", cleaned):
        raise ConfigurationError(f"Invalid Telegram command name: {name!r}")

    return cleaned.lower()


def parse_command(message: Message) -> Command | None:
    text = message.text
    if not text or not text.startswith("/"):
        return None

    parts = text.split(maxsplit=1)
    match = _COMMAND_TOKEN_RE.match(parts[0])
    if match is None:
        return None

    name = match.group(1).lower()
    mention = match.group(2).lower() if match.group(2) else None
    raw_args = parts[1].strip() if len(parts) > 1 else ""
    # Split on whitespace instead of shlex so unmatched quotes in user text never fail.
    args = tuple(raw_args.split()) if raw_args else ()

    return Command(
        name=name,
        args=args,
        raw_args=raw_args,
        message=message,
        mention=mention,
    )
