from __future__ import annotations

from collections.abc import Iterable

from ..errors import ConfigurationError
from ..models import Update

__all__ = ["is_authorized", "merge_ids", "parse_id_list"]


def parse_id_list(raw: str | None) -> frozenset[int]:
    """Parse comma-separated Telegram integer IDs, including negative group IDs.

    Return an empty frozenset for None or blank input. Raise ConfigurationError on any
    non-integer token.
    """
    if raw is None or not raw.strip():
        return frozenset()

    ids: set[int] = set()

    for token in raw.split(","):
        cleaned = token.strip()
        if not cleaned:
            continue

        try:
            ids.add(int(cleaned))
        except ValueError as err:
            raise ConfigurationError(
                f"Invalid Telegram ID {cleaned!r} in ID list {raw!r}."
            ) from err

    return frozenset(ids)


def merge_ids(base: set[int], extra: Iterable[int] | None) -> frozenset[int]:
    if extra is None:
        return frozenset(base)

    return frozenset(base) | frozenset(int(item) for item in extra)


def is_authorized(
    update: Update,
    allowed_chats: frozenset[int],
    allowed_users: frozenset[int],
) -> bool:
    if allowed_chats and update.chat_id not in allowed_chats:
        return False

    return not (allowed_users and update.user_id not in allowed_users)
