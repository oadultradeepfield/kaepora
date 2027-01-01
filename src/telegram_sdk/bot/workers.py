from __future__ import annotations

import hmac
import importlib
import json
from collections.abc import Callable, Coroutine, Mapping
from dataclasses import dataclass
from typing import Any

from ..errors import ConfigurationError
from ..fp import NOTHING, Err, Ok, Option, Result, option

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

    Return HTTP 405 for non-POST requests, 401 when X-Telegram-Bot-Api-Secret-Token
    fails constant-time comparison, 400 for invalid JSON or non-object payloads, and 200
    after dispatch. Raise ConfigurationError if background is True without wait_until.
    """
    make_response = response_factory or _default_response

    auth_result = _check_method(request).and_then(lambda _: _check_secret(request, webhook_secret))

    if isinstance(auth_result, Err):
        status, message = auth_result.error
        return make_response(status, message)

    raw_body = await request.text()
    parsed = _decode_update(raw_body)

    match parsed:
        case Err((status, message)):
            return make_response(status, message)
        case Ok(payload):
            pass

    if background and wait_until is None:
        raise ConfigurationError("background=True requires passing wait_until=ctx.waitUntil.")

    update_task = dispatch(payload)

    if background:
        assert wait_until is not None
        wait_until(update_task)
        return make_response(200, "OK")

    await update_task
    return make_response(200, "OK")


def _default_response(status: int, body: str) -> Any:
    return (
        _import_attr("workers", "Response")
        .map(lambda cls: cls(body, status=status))
        .or_else(
            lambda: _import_attr("js", "Response").map(lambda cls: cls.new(body, status=status))
        )
        .unwrap_or_else(lambda: WebhookResponse(status=status, body=body))
    )


def _check_method(request: Any) -> Result[None, tuple[int, str]]:
    method = str(getattr(request, "method", "")).upper()
    if method != "POST":
        return Err((405, "Method Not Allowed"))

    return Ok(None)


def _check_secret(
    request: Any,
    webhook_secret: str | None,
) -> Result[None, tuple[int, str]]:
    if webhook_secret is None:
        return Ok(None)

    matched = (
        _get_header(request, TELEGRAM_SECRET_HEADER)
        .filter(lambda provided: hmac.compare_digest(provided, webhook_secret))
        .is_some()
    )

    if not matched:
        return Err((401, "Unauthorized"))

    return Ok(None)


def _decode_update(raw_body: str) -> Result[Mapping[str, Any], tuple[int, str]]:
    try:
        payload = json.loads(raw_body)
    except json.JSONDecodeError:
        return Err((400, "Invalid JSON"))

    if not isinstance(payload, Mapping):
        return Err((400, "Invalid Update Payload"))

    return Ok(payload)


def _get_header(request: Any, name: str) -> Option[str]:
    headers = getattr(request, "headers", None)
    if headers is None:
        return NOTHING

    if isinstance(headers, Mapping):
        lower_target = name.lower()
        for key, value in headers.items():
            if str(key).lower() == lower_target:
                return option(str(value))

        return NOTHING

    getter = getattr(headers, "get", None)
    if callable(getter):
        return option(getter(name)).map(str)

    return NOTHING


def _import_attr(module_name: str, attr_name: str) -> Option[Any]:
    # Dynamic import avoids missing-import errors outside Pyodide and avoids shadowing
    # Cloudflare's top-level workers module with telegram_sdk.bot.workers.
    try:
        module = importlib.import_module(module_name)
    except ImportError:
        return NOTHING

    return option(getattr(module, attr_name, None))
