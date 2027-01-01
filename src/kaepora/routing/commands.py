from __future__ import annotations

from ..errors import ConfigurationError
from ..models import Command, Message

__all__ = ["normalize_command_name", "parse_command"]

MAX_COMMAND_LENGTH = 32


def normalize_command_name(name: str) -> str:
    cleaned = name.strip().removeprefix("/")
    if not _is_command_name(cleaned):
        raise ConfigurationError(f"Invalid Telegram command name: {name!r}")

    return cleaned.lower()


def parse_command(message: Message) -> Command | None:
    text = message.text
    if not text or not text.startswith("/"):
        return None

    parts = text.split(maxsplit=1)
    header = _parse_header(parts[0])
    if header is None:
        return None

    name, mention = header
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


def _parse_header(token: str) -> tuple[str, str | None] | None:
    body = token.removeprefix("/")
    name, has_mention, mention = body.partition("@")

    if not _is_command_name(name):
        return None

    if has_mention and not _is_bot_mention(mention):
        return None

    return name.lower(), (mention.lower() if has_mention else None)


def _is_command_name(value: str) -> bool:
    return 1 <= len(value) <= MAX_COMMAND_LENGTH and _is_ascii_word(value)


def _is_bot_mention(value: str) -> bool:
    return bool(value) and _is_ascii_word(value)


def _is_ascii_word(value: str) -> bool:
    return all(ch.isascii() and (ch.isalnum() or ch == "_") for ch in value)
