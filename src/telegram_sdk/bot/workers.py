from __future__ import annotations

import hmac
import importlib
import json
from collections.abc import Callable, Coroutine, Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import ConfigurationError

__all__ = [
    "TELEGRAM_SECRET_HEADER",
    "ResponseFactory",
    "WaitUntil",
    "WebhookResponse",
    "handle_webhook_http",
]

TELEGRAM_SECRET_HEADER = "X-Telegram-Bot-Api-Secret-Token"

type WaitUntil = Callable[[Coroutine[Any, Any, Any]], Any]
type ResponseFactory = Callable[[int, str], Any]
type UpdateDispatch = Callable[[Mapping[str, Any]], Coroutine[Any, Any, bool]]


@dataclass(frozen=True, slots=True)
class WebhookResponse:
    """HTTP response used outside Cloudflare Workers."""

    status: int
    body: str


async def handle_webhook_http(
    request: Any,
    *,
    dispatch: UpdateDispatch,
    webhook_secret: str | None = None,
    wait_until: WaitUntil | None = None,
    background: bool = False,
    response_factory: ResponseFactory | None = None,
) -> Any:
    """Verify POST, X-Telegram-Bot-Api-Secret-Token, and JSON before dispatch.

    Return 405, 401, 400, or 200.
    """
    make_response = response_factory or _default_response

    method = str(getattr(request, "method", "")).upper()
    if method != "POST":
        return make_response(405, "Method Not Allowed")

    if webhook_secret is not None:
        provided = _get_header(request, TELEGRAM_SECRET_HEADER)
        if provided is None or not hmac.compare_digest(provided, webhook_secret):
            return make_response(401, "Unauthorized")

    raw_body = await request.text()

    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return make_response(400, "Invalid JSON")

    if not isinstance(payload, Mapping):
        return make_response(400, "Invalid Update Payload")

    if background and wait_until is None:
        raise ConfigurationError(
            "background=True requires passing wait_until=ctx.waitUntil."
        )

    coro = dispatch(payload)

    if background:
        assert wait_until is not None
        wait_until(coro)
        return make_response(200, "OK")

    await coro
    return make_response(200, "OK")


def _default_response(status: int, body: str) -> Any:
    try:
        workers_mod = importlib.import_module("workers")
    except ImportError:
        workers_mod = None

    response_cls = getattr(workers_mod, "Response", None)
    if response_cls is not None:
        return response_cls(body, status=status)

    try:
        js_mod = importlib.import_module("js")
    except ImportError:
        js_mod = None

    js_response = getattr(js_mod, "Response", None)
    if js_response is not None:
        return js_response.new(body, status=status)

    return WebhookResponse(status=status, body=body)


def _get_header(request: Any, name: str) -> str | None:
    headers = getattr(request, "headers", None)
    if headers is None:
        return None

    if isinstance(headers, Mapping):
        lower_target = name.lower()
        for key, value in headers.items():
            if str(key).lower() == lower_target:
                return str(value)

        return None

    getter = getattr(headers, "get", None)
    if callable(getter):
        value = getter(name)
        return None if value is None else str(value)

    return None
