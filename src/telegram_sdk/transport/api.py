from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ..errors import ConfigurationError, TelegramAPIError
from .base import Transport

__all__ = ["DEFAULT_API_BASE_URL", "TelegramAPI"]

DEFAULT_API_BASE_URL = "https://api.telegram.org"


class TelegramAPI:
    def __init__(
        self,
        token: str,
        transport: Transport,
        *,
        base_url: str = DEFAULT_API_BASE_URL,
    ) -> None:
        if not token:
            raise ConfigurationError("Telegram bot token must not be empty.")

        self._token = token
        self._transport = transport
        self._base_url = base_url.rstrip("/")

    def __repr__(self) -> str:
        # Omit the bot token so logs and tracebacks do not leak credentials.
        return f"TelegramAPI(base_url={self._base_url!r})"

    async def call(
        self,
        method: str,
        payload: Mapping[str, Any] | None = None,
    ) -> Any:
        url = f"{self._base_url}/bot{self._token}/{method}"

        body_payload = {
            key: value for key, value in (payload or {}).items() if value is not None
        }

        response = await self._transport.post_json(url, body_payload)

        try:
            parsed = json.loads(response.body)
        except json.JSONDecodeError as err:
            raise TelegramAPIError(
                method,
                status_code=response.status,
                description=f"Invalid JSON response: {response.body[:200]}",
            ) from err

        if not isinstance(parsed, Mapping):
            raise TelegramAPIError(
                method,
                status_code=response.status,
                description="Unexpected non-object JSON response from Telegram.",
            )

        if response.status >= 400 or not parsed.get("ok"):
            raw_error_code = parsed.get("error_code")
            error_code = raw_error_code if isinstance(raw_error_code, int) else None
            description = str(parsed.get("description", "Unknown Telegram API error"))

            raise TelegramAPIError(
                method,
                status_code=response.status,
                error_code=error_code,
                description=description,
            )

        return parsed.get("result")
