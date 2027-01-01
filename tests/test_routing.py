from __future__ import annotations

import unittest
from typing import Any, assert_type, cast

from kaepora import (
    Bot,
    Button,
    Callback,
    CallbackDataError,
    Command,
    ConfigurationError,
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
            assert_type(target, str)
            assert_type(cmd.arg(0), str | None)

            await ctx.reply(
                f"Hello <b>{escape_html(target)}</b>",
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

        turn = await runner.send_command("/start@my_personal_bot <Alice> extra")
        self.assertTrue(turn.handled)
        self.assertEqual(seen_env, [{"stage": "dev"}])
        self.assertEqual(len(turn.replies), 1)
        self.assertEqual(turn.reply.text, "Hello <b>&lt;Alice&gt;</b>")
        self.assertEqual(turn.reply.parse_mode, ParseMode.HTML)
        self.assertEqual(turn.reply.button_labels, ("Done #42", "Docs"))
        self.assertEqual(turn.reply.button_callbacks, ("todo:done:42",))

        self.assertEqual(
            turn.reply.reply_markup,
            {
                "inline_keyboard": [
                    [{"text": "Done #42", "callback_data": "todo:done:42"}],
                    [{"text": "Docs", "url": "https://example.com"}],
                ]
            },
        )

        click_turn = await runner.click("todo:done:42", message_id=77)
        self.assertTrue(click_turn.handled)
        self.assertEqual(len(click_turn.edits), 1)
        self.assertEqual(click_turn.edit.message_id, 77)
        self.assertEqual(click_turn.edit.text, "Completed #42")
        self.assertEqual(len(click_turn.acks), 1)
        self.assertEqual(click_turn.ack.callback_query_id, "cbq-1")

        photo_turn = await runner.send_message(photo=True, caption="sunset")
        self.assertTrue(photo_turn.handled)
        self.assertEqual(photo_turn.reply.text, "Photo caption: sunset")

        text_turn = await runner.send_message("plain <text>")
        self.assertTrue(text_turn.handled)

        self.assertEqual(
            [c.method for c in text_turn.calls],
            ["sendChatAction", "sendMessage"],
        )

        self.assertIsNone(text_turn.reply.parse_mode)

    async def test_explicit_ack_prevents_duplicate_auto_ack(self) -> None:
        async def on_confirm(ctx: Context, cb: Callback) -> None:
            await ctx.ack(f"Confirmed {cb.params['rest']}", alert=True)

        bot = Bot().callback("confirm:{*rest}", on_confirm)
        runner = TestBot(bot)

        turn = await runner.click("confirm:order:99:express")
        self.assertTrue(turn.handled)
        self.assertEqual(len(turn.acks), 1)
        self.assertEqual(turn.ack.text, "Confirmed order:99:express")
        self.assertTrue(turn.ack.alert)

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

    async def test_context_only_handlers_and_zero_arg_rejection(self) -> None:
        async def on_ping(ctx: Context) -> None:
            await ctx.reply("pong")

        async def on_ok(ctx: Context) -> None:
            await ctx.edit("done")

        async def on_any(ctx: Context) -> None:
            await ctx.reply("heard")

        bot = Bot().command("/ping", on_ping).callback("ok", on_ok).message(on_any)
        runner = TestBot(bot)

        self.assertEqual((await runner.send_command("/ping")).reply.text, "pong")
        self.assertEqual((await runner.click("ok")).edit.text, "done")
        self.assertEqual((await runner.send_message("hello")).reply.text, "heard")

        async def bad_handler() -> None:
            return None

        with self.assertRaises(ConfigurationError):
            Bot().command("/bad", cast(Any, bad_handler))


if __name__ == "__main__":
    unittest.main()
