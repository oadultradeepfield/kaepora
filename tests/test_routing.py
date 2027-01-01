from __future__ import annotations

import unittest
from typing import Any

from telegram_sdk import (
    Bot,
    Button,
    Callback,
    CallbackDataError,
    Command,
    Context,
    InlineKeyboard,
    Message,
    ParseMode,
    TestBot,
    all_of,
    escape_html,
    has_photo,
    has_text,
    is_private,
)


class RoutingAndContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_command_callback_and_message_routing(self) -> None:
        seen_env: list[Any] = []

        async def on_start(ctx: Context, cmd: Command) -> None:
            seen_env.append(ctx.env)
            target = cmd.arg(0, "world")

            await ctx.reply(
                f"Hello <b>{escape_html(str(target))}</b>",
                buttons=[
                    [("Done #42", "todo:done:42")],
                    [Button.link("Docs", "https://example.com")],
                ],
            )

        async def on_done(ctx: Context, cb: Callback) -> None:
            await ctx.edit(f"Completed #{cb.params['id']}")

        async def on_photo(ctx: Context, msg: Message) -> None:
            await ctx.reply(f"Photo caption: {msg.caption or 'none'}")

        async def on_text(ctx: Context, msg: Message) -> None:
            await ctx.typing()
            await ctx.reply(f"Echo: {msg.text}", parse_mode=None)

        bot = (
            Bot(bot_username="my_personal_bot")
            .command("/start", on_start, description="Start bot")
            .callback("todo:done:{id}", on_done)
            .message(on_photo, when=has_photo)
            .message(on_text, when=all_of(has_text, is_private))
        )

        runner = TestBot(bot, env={"stage": "dev"})

        handled = await runner.send_command("/start@my_personal_bot <Alice> extra")
        self.assertTrue(handled)
        self.assertEqual(seen_env, [{"stage": "dev"}])
        self.assertEqual(len(runner.replies), 1)
        self.assertEqual(runner.replies[0]["text"], "Hello <b>&lt;Alice&gt;</b>")
        self.assertEqual(runner.replies[0]["parse_mode"], ParseMode.HTML)

        self.assertEqual(
            runner.replies[0]["reply_markup"],
            {
                "inline_keyboard": [
                    [{"text": "Done #42", "callback_data": "todo:done:42"}],
                    [{"text": "Docs", "url": "https://example.com"}],
                ]
            },
        )

        runner.clear_calls()
        self.assertTrue(await runner.click("todo:done:42", message_id=77))
        self.assertEqual(len(runner.edits), 1)
        self.assertEqual(runner.edits[0]["message_id"], 77)
        self.assertEqual(runner.edits[0]["text"], "Completed #42")
        self.assertEqual(len(runner.acks), 1)
        self.assertEqual(runner.acks[0]["callback_query_id"], "cbq-1")

        runner.clear_calls()
        self.assertTrue(await runner.send_message(photo=True, caption="sunset"))
        self.assertEqual(runner.replies[0]["text"], "Photo caption: sunset")

        runner.clear_calls()
        self.assertTrue(await runner.send_message("plain <text>"))

        self.assertEqual(
            [c.method for c in runner.calls],
            ["sendChatAction", "sendMessage"],
        )

        self.assertNotIn("parse_mode", runner.replies[0])

    async def test_explicit_ack_prevents_duplicate_auto_ack(self) -> None:
        async def on_confirm(ctx: Context, cb: Callback) -> None:
            await ctx.ack(f"Confirmed {cb.params['rest']}", alert=True)

        bot = Bot().callback("confirm:{*rest}", on_confirm)
        runner = TestBot(bot)

        self.assertTrue(await runner.click("confirm:order:99:express"))
        self.assertEqual(len(runner.acks), 1)
        self.assertEqual(runner.acks[0]["text"], "Confirmed order:99:express")
        self.assertTrue(runner.acks[0]["show_alert"])

    async def test_mention_for_other_bot_is_not_dispatched_as_command(self) -> None:
        fallback_seen: list[str] = []

        async def on_start(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.reply("started")

        async def on_fallback(ctx: Context, msg: Message) -> None:
            del ctx
            fallback_seen.append(msg.text or "")

        bot = Bot(bot_username="mybot").command("/start", on_start).message(on_fallback)
        runner = TestBot(bot)

        await runner.send_command("/start@otherbot")
        self.assertEqual(runner.replies, [])
        self.assertEqual(fallback_seen, ["/start@otherbot"])

    def test_keyboard_builder_and_utf8_callback_limit(self) -> None:
        kb = InlineKeyboard().row(("A", "a:1"), Button.link("Site", "https://x.dev"))
        self.assertEqual(len(kb.to_reply_markup()["inline_keyboard"]), 1)

        with self.assertRaises(CallbackDataError):
            Button.callback("Too long", "x" * 65)

        with self.assertRaises(CallbackDataError):
            Button.callback("Multi-byte", "\U0001f525" * 17)


if __name__ == "__main__":
    unittest.main()
