from __future__ import annotations

from collections.abc import Iterable, Sequence

from ..transport import TelegramAPI, Transport, WorkersFetchTransport

__all__ = ["register_webhook", "publish_commands"]


async def register_webhook(
    url: str,
    *,
    token: str,
    secret_token: str | None = None,
    allowed_updates: Sequence[str] | None = None,
    drop_pending_updates: bool = False,
    transport: Transport | None = None,
) -> bool:
    api = TelegramAPI(token, transport or WorkersFetchTransport())

    result = await api.call(
        "setWebhook",
        {
            "url": url,
            "secret_token": secret_token,
            "allowed_updates": (
                list(allowed_updates) if allowed_updates is not None else None
            ),
            "drop_pending_updates": True if drop_pending_updates else None,
        },
    )

    return bool(result)


async def publish_commands(
    commands: Iterable[tuple[str, str]],
    *,
    token: str,
    transport: Transport | None = None,
) -> bool:
    payload = [
        {"command": name, "description": description} for name, description in commands
    ]

    api = TelegramAPI(token, transport or WorkersFetchTransport())
    result = await api.call("setMyCommands", {"commands": payload})
    return bool(result)
