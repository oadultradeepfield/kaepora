from __future__ import annotations

__all__ = [
    "CallbackDataError",
    "ConfigurationError",
    "StateError",
    "TelegramAPIError",
    "TelegramSDKError",
    "UnwrapError",
    "WebhookAuthError",
]


class TelegramSDKError(Exception):
    """Root exception for all telegram_sdk failures."""


class ConfigurationError(TelegramSDKError):
    pass


class CallbackDataError(TelegramSDKError):
    pass


class WebhookAuthError(TelegramSDKError):
    pass


class StateError(TelegramSDKError):
    pass


class UnwrapError(TelegramSDKError):
    pass


class TelegramAPIError(TelegramSDKError):
    def __init__(
        self,
        method: str,
        *,
        status_code: int,
        description: str,
        error_code: int | None = None,
    ) -> None:
        self.method = method
        self.status_code = status_code
        self.error_code = error_code
        self.description = description
        code_info = f" ({error_code})" if error_code is not None else ""

        super().__init__(
            f"Telegram API call {method!r} failed with HTTP {status_code}{code_info}: {description}"
        )
