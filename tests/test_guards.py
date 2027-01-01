from __future__ import annotations

import unittest

from telegram_sdk import (
    Bot,
    Command,
    ConfigurationError,
    Context,
    TestBot,
    parse_id_list,
)


class GuardsAndErrorHandlingTests(unittest.IsolatedAsyncioTestCase):
    async def test_allowlist_and_unauthorized_hook(self) -> None:
        unauthorized_chats: list[int | None] = []

        async def on_ping(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.reply("pong")

        async def on_unauth(ctx: Context) -> None:
            unauthorized_chats.append(ctx.chat_id)

        bot = (
            Bot()
            .allow_chats([100])
            .command("/ping", on_ping)
            .on_unauthorized(on_unauth)
        )

        runner = TestBot(bot, allowed_chats=parse_id_list("200, 300"))

        self.assertFalse(await runner.send_command("/ping", chat_id=999))
        self.assertEqual(unauthorized_chats, [999])
        self.assertEqual(runner.replies, [])

        self.assertTrue(await runner.send_command("/ping", chat_id=100))
        self.assertTrue(await runner.send_command("/ping", chat_id=200))
        self.assertEqual(len(runner.replies), 2)

    async def test_error_handler_catches_handler_exceptions(self) -> None:
        errors: list[str] = []

        async def boom(ctx: Context, cmd: Command) -> None:
            del ctx, cmd
            raise RuntimeError("kaboom")

        async def handle_error(ctx: Context, err: Exception) -> None:
            errors.append(str(err))
            await ctx.reply("Something went wrong")

        bot = Bot().command("/boom", boom).on_error(handle_error)
        runner = TestBot(bot)

        self.assertFalse(await runner.send_command("/boom"))
        self.assertEqual(errors, ["kaboom"])
        self.assertEqual(runner.replies[0]["text"], "Something went wrong")

    def test_parse_id_list_validation(self) -> None:
        self.assertEqual(parse_id_list(" 12, -100456 , "), frozenset({12, -100456}))
        self.assertEqual(parse_id_list(None), frozenset())

        with self.assertRaises(ConfigurationError):
            parse_id_list("12,abc")


if __name__ == "__main__":
    unittest.main()
