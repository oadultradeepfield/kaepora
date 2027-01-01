from __future__ import annotations

import json
from collections.abc import Mapping
from typing import Any

from ..errors import ConfigurationError, TelegramAPIError
from ..fp import Err, Ok, Result, unwrap_or_raise
from .base import Transport, TransportResponse

__all__ = ["DEFAULT_API_BASE_URL", "TelegramAPI"]

DEFAULT_API_BASE_URL = "https://api.telegram.org"


class TelegramAPI:
    """Telegram Bot API JSON client.

    Strips None fields before sending. Use call() to raise TelegramAPIError on failure,
    or call_result() to inspect errors as Result without raising.
    """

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
        return unwrap_or_raise(await self.call_result(method, payload))

    async def call_result(
        self,
        method: str,
        payload: Mapping[str, Any] | None = None,
    ) -> Result[Any, TelegramAPIError]:
        url = f"{self._base_url}/bot{self._token}/{method}"

        body_payload = {key: value for key, value in (payload or {}).items() if value is not None}

        response = await self._transport.post_json(url, body_payload)
        return _parse_api_response(method, response)


def _parse_api_response(
    method: str,
    response: TransportResponse,
) -> Result[Any, TelegramAPIError]:
    return _decode_json_object(method, response).and_then(
        lambda parsed: _extract_result(method, response.status, parsed)
    )


def _decode_json_object(
    method: str,
    response: TransportResponse,
) -> Result[Mapping[str, Any], TelegramAPIError]:
    try:
        parsed = json.loads(response.body)
    except json.JSONDecodeError:
        return Err(
            TelegramAPIError(
                method,
                status_code=response.status,
                description=f"Invalid JSON response: {response.body[:200]}",
            )
        )

    if not isinstance(parsed, Mapping):
        return Err(
            TelegramAPIError(
                method,
                status_code=response.status,
                description="Unexpected non-object JSON response from Telegram.",
            )
        )

    return Ok(parsed)


def _extract_result(
    method: str,
    status_code: int,
    parsed: Mapping[str, Any],
) -> Result[Any, TelegramAPIError]:
    if status_code >= 400 or not parsed.get("ok"):
        raw_error_code = parsed.get("error_code")
        error_code = raw_error_code if isinstance(raw_error_code, int) else None
        description = str(parsed.get("description", "Unknown Telegram API error"))

        return Err(
            TelegramAPIError(
                method,
                status_code=status_code,
                error_code=error_code,
                description=description,
            )
        )

    return Ok(parsed.get("result"))
