from __future__ import annotations

import asyncio
import json
import unittest
from dataclasses import dataclass
from typing import Any

from telegram_sdk import (
    Bot,
    Command,
    ConfigurationError,
    Context,
    MemoryTransport,
    TelegramAPI,
    TelegramAPIError,
)


@dataclass
class _FakeRequest:
    method: str
    headers: dict[str, str]
    body: str

    async def text(self) -> str:
        return self.body


class WorkerWebhookAndApiTests(unittest.IsolatedAsyncioTestCase):
    async def test_worker_request_secret_methods_and_background_mode(self) -> None:
        async def on_ping(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.reply("pong")

        bot = Bot().command("/ping", on_ping)
        transport = MemoryTransport()

        update_json = json.dumps(
            {
                "update_id": 1,
                "message": {
                    "message_id": 10,
                    "chat": {"id": 1, "type": "private"},
                    "from": {"id": 2, "first_name": "Ada"},
                    "text": "/ping",
                },
            }
        )

        resp = await bot.handle_worker_request(
            _FakeRequest("GET", {}, ""),
            token="tok",
            transport=transport,
        )

        self.assertEqual(resp.status, 405)

        resp = await bot.handle_worker_request(
            _FakeRequest(
                "POST",
                {"x-telegram-bot-api-secret-token": "wrong"},
                update_json,
            ),
            token="tok",
            webhook_secret="secret-123",
            transport=transport,
        )

        self.assertEqual(resp.status, 401)

        resp = await bot.handle_worker_request(
            _FakeRequest(
                "POST",
                {"X-Telegram-Bot-Api-Secret-Token": "secret-123"},
                "{not-json",
            ),
            token="tok",
            webhook_secret="secret-123",
            transport=transport,
        )

        self.assertEqual(resp.status, 400)

        resp = await bot.handle_worker_request(
            _FakeRequest(
                "POST",
                {"x-telegram-bot-api-secret-token": "secret-123"},
                update_json,
            ),
            token="tok",
            webhook_secret="secret-123",
            transport=transport,
        )

        self.assertEqual(resp.status, 200)
        self.assertEqual(len(transport.calls), 1)

        with self.assertRaises(ConfigurationError):
            await bot.handle_worker_request(
                _FakeRequest(
                    "POST",
                    {"X-Telegram-Bot-Api-Secret-Token": "secret-123"},
                    update_json,
                ),
                token="tok",
                webhook_secret="secret-123",
                transport=transport,
                background=True,
            )

        transport.clear()
        scheduled: list[asyncio.Task[Any]] = []

        resp = await bot.handle_worker_request(
            _FakeRequest(
                "POST",
                {"X-Telegram-Bot-Api-Secret-Token": "secret-123"},
                update_json,
            ),
            token="tok",
            webhook_secret="secret-123",
            transport=transport,
            background=True,
            wait_until=lambda coro: scheduled.append(asyncio.create_task(coro)),
        )

        self.assertEqual(resp.status, 200)
        self.assertEqual(len(scheduled), 1)
        await asyncio.gather(*scheduled)
        self.assertEqual(len(transport.calls), 1)

    async def test_setup_helpers(self) -> None:
        async def noop(ctx: Context, cmd: Command) -> None:
            del ctx, cmd

        bot = (
            Bot()
            .command("/start", noop, description="Start")
            .command("/hidden", noop)
            .command("/help", noop, description="Show help")
        )

        transport = MemoryTransport()

        self.assertTrue(
            await bot.set_webhook(
                "https://bot.example.workers.dev/webhook",
                token="tok",
                secret_token="sec",
                allowed_updates=["message", "callback_query"],
                transport=transport,
            )
        )

        self.assertTrue(await bot.sync_commands(token="tok", transport=transport))

        self.assertEqual(transport.calls[0].method, "setWebhook")
        self.assertEqual(transport.calls[0].payload["secret_token"], "sec")
        self.assertEqual(transport.calls[1].method, "setMyCommands")

        self.assertEqual(
            transport.calls[1].payload["commands"],
            [
                {"command": "start", "description": "Start"},
                {"command": "help", "description": "Show help"},
            ],
        )

    async def test_telegram_api_error_and_token_redaction(self) -> None:
        transport = MemoryTransport(
            responder=lambda method, payload: {
                "_status": 400,
                "ok": False,
                "error_code": 400,
                "description": "Bad Request: chat not found",
            }
        )

        api = TelegramAPI("super-secret-token", transport)
        self.assertNotIn("super-secret-token", repr(api))

        with self.assertRaises(TelegramAPIError) as exc_ctx:
            await api.call("sendMessage", {"chat_id": 1, "text": "hi"})

        self.assertEqual(exc_ctx.exception.error_code, 400)
        self.assertIn("chat not found", str(exc_ctx.exception))


if __name__ == "__main__":
    unittest.main()
