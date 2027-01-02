from __future__ import annotations

import unittest
from dataclasses import dataclass

from kaepora import (
    Bot,
    Command,
    ConfigurationError,
    Context,
    DefaultStateKey,
    MemoryStateStore,
    MemoryTransport,
    Messenger,
    ParseMode,
    ScheduledContext,
    ScheduledEvent,
    StateError,
    StateKey,
    StateScope,
    StateStores,
    TelegramAPI,
    TestBot,
)


@dataclass
class _JsStyleController:
    cron: str
    scheduledTime: int


@dataclass
class _PyStyleController:
    cron: str
    scheduled_time: int


class ScheduledContextTests(unittest.IsolatedAsyncioTestCase):
    async def test_messenger_operations_and_parse_mode_overrides(self) -> None:
        transport = MemoryTransport()
        messenger = Messenger(
            TelegramAPI("secret-tok", transport),
            default_parse_mode=ParseMode.HTML,
        )

        self.assertNotIn("secret-tok", repr(messenger))

        event = ScheduledEvent(cron="0 9 * * *", scheduled_time=1_700_000_000_000)

        ctx = ScheduledContext(
            event=event,
            messenger=messenger,
            env={"STAGE": "prod"},
        )

        self.assertIs(ctx.event, event)
        self.assertIs(ctx.messenger, messenger)
        self.assertEqual(ctx.cron, "0 9 * * *")
        self.assertEqual(ctx.scheduled_time, 1_700_000_000_000)
        self.assertEqual(ctx.env, {"STAGE": "prod"})

        await ctx.messenger.send(
            42,
            "<b>Morning!</b>",
            buttons=[[("Ack", "digest:ack")]],
            disable_notification=True,
            extra={"protect_content": True},
        )

        await ctx.messenger.send(42, "Plain text", parse_mode=None)
        await ctx.messenger.edit(42, 77, "Updated", buttons=[[("Done", "digest:done")]])
        self.assertTrue(await ctx.messenger.delete(42, 77))
        self.assertTrue(await ctx.messenger.typing(42, action="upload_document"))
        await ctx.messenger.call("pinChatMessage", {"chat_id": 42, "message_id": 77})

        self.assertEqual(
            [call.method for call in transport.calls],
            [
                "sendMessage",
                "sendMessage",
                "editMessageText",
                "deleteMessage",
                "sendChatAction",
                "pinChatMessage",
            ],
        )

        first = transport.calls[0].payload
        self.assertEqual(first["chat_id"], 42)
        self.assertEqual(first["parse_mode"], "HTML")
        self.assertTrue(first["disable_notification"])
        self.assertTrue(first["protect_content"])
        self.assertIn("inline_keyboard", first["reply_markup"])

        second = transport.calls[1].payload
        self.assertNotIn("parse_mode", second)

        edit_payload = transport.calls[2].payload
        self.assertEqual(edit_payload["chat_id"], 42)
        self.assertEqual(edit_payload["message_id"], 77)
        self.assertEqual(edit_payload["parse_mode"], "HTML")

        delete_payload = transport.calls[3].payload
        self.assertEqual(delete_payload, {"chat_id": 42, "message_id": 77})

        typing_payload = transport.calls[4].payload
        self.assertEqual(typing_payload, {"chat_id": 42, "action": "upload_document"})

        pin_payload = transport.calls[5].payload
        self.assertEqual(pin_payload, {"chat_id": 42, "message_id": 77})

    async def test_scheduled_event_from_controller_variants(self) -> None:
        js_ctrl = _JsStyleController(cron=" 0 9 * * * ", scheduledTime=1_700_000_000_000)
        js_event = ScheduledEvent.from_controller(js_ctrl)
        self.assertEqual(js_event.cron, "0 9 * * *")
        self.assertEqual(js_event.scheduled_time, 1_700_000_000_000)
        self.assertIs(js_event.controller, js_ctrl)

        py_ctrl = _PyStyleController(cron="*/5 * * * *", scheduled_time=1_700_000_123_000)
        py_event = ScheduledEvent.from_controller(py_ctrl)
        self.assertEqual(py_event.cron, "*/5 * * * *")
        self.assertEqual(py_event.scheduled_time, 1_700_000_123_000)

        none_event = ScheduledEvent.from_controller(None)
        self.assertEqual(none_event.cron, "")
        self.assertIsNone(none_event.scheduled_time)
        self.assertIsNone(none_event.controller)

        existing = ScheduledEvent(cron="0 9 * * *", scheduled_time=123)
        self.assertIs(ScheduledEvent.from_controller(existing), existing)

    async def test_state_and_named_stores_with_rescoping(self) -> None:
        transport = MemoryTransport()
        messenger = Messenger(TelegramAPI("tok", transport))
        primary = MemoryStateStore()
        prefs = MemoryStateStore(prefix="prefs", scope=StateScope.USER)

        subs_key = DefaultStateKey[list[int]]("subscribers", [], scope=StateScope.GLOBAL)
        note_key = StateKey[str]("note")
        tz_key = StateKey.with_default("tz", "UTC", scope=StateScope.USER)

        ctx = ScheduledContext(
            event=ScheduledEvent(cron="0 9 * * *"),
            messenger=messenger,
            stores=StateStores.bind(primary, {"prefs": prefs}),
        )

        await ctx.state.set(subs_key, [10, 20])
        await ctx.state.for_chat(10).set(note_key, "Ship v0.4")
        await ctx.store("prefs").for_user(7).set(tz_key, "Asia/Bangkok")

        self.assertEqual(await ctx.state.get(subs_key), [10, 20])
        self.assertEqual(await ctx.state.for_chat(10).get(note_key), "Ship v0.4")
        self.assertIsNone(await ctx.state.for_chat(20).get(note_key))
        self.assertEqual(await ctx.store("prefs").for_user(7).get(tz_key), "Asia/Bangkok")

        with self.assertRaises(StateError):
            ctx.store("missing")

        bare_ctx = ScheduledContext(
            event=ScheduledEvent(cron=""),
            messenger=messenger,
        )

        with self.assertRaises(StateError):
            _ = bare_ctx.state


class BotScheduledDispatchTests(unittest.IsolatedAsyncioTestCase):
    async def test_multi_match_cron_routing_and_handler_arities(self) -> None:
        order: list[str] = []

        async def morning_only(ctx: ScheduledContext) -> None:
            order.append(f"morning:{ctx.cron}")
            await ctx.messenger.send(42, "Good morning")

        async def morning_or_evening(ctx: ScheduledContext, event: ScheduledEvent) -> None:
            order.append(f"pair:{event.cron}:{event.scheduled_time}")
            await ctx.messenger.send(42, f"Digest ({event.cron})")

        async def catch_all(ctx: ScheduledContext) -> None:
            order.append(f"all:{ctx.cron}")

        bot = (
            Bot()
            .scheduled(" 0 9 * * * ", morning_only)
            .scheduled(("0 9 * * *", "0 18 * * *"), morning_or_evening)
            .scheduled(catch_all)
        )

        transport = MemoryTransport()
        ctrl = _JsStyleController(cron="0 9 * * *", scheduledTime=1_700_000_000_000)

        ran = await bot.handle_scheduled(ctrl, token="tok", transport=transport)
        self.assertEqual(ran, 3)
        self.assertEqual(
            order,
            [
                "morning:0 9 * * *",
                "pair:0 9 * * *:1700000000000",
                "all:0 9 * * *",
            ],
        )
        self.assertEqual(len(transport.calls), 2)

        order.clear()
        transport.clear()

        ran_evening = await bot.handle_scheduled(
            ScheduledEvent(cron="0 18 * * *", scheduled_time=1_700_000_500_000),
            token="tok",
            transport=transport,
        )

        self.assertEqual(ran_evening, 2)
        self.assertEqual(order, ["pair:0 18 * * *:1700000500000", "all:0 18 * * *"])
        self.assertEqual(len(transport.calls), 1)

        order.clear()
        ran_other = await bot.handle_scheduled(
            ScheduledEvent(cron="*/5 * * * *"),
            token="tok",
            transport=transport,
        )
        self.assertEqual(ran_other, 1)
        self.assertEqual(order, ["all:*/5 * * * *"])

    async def test_unmatched_cron_validation_and_error_propagation(self) -> None:
        async def bad_zero_arg() -> None:
            return None

        async def exploding(ctx: ScheduledContext) -> None:
            del ctx
            raise RuntimeError("cron boom")

        bot = Bot()

        with self.assertRaises(ConfigurationError):
            bot.scheduled(bad_zero_arg)  # type: ignore[arg-type]

        with self.assertRaises(ConfigurationError):
            bot.scheduled("0 9 * * *")  # type: ignore[arg-type]

        with self.assertRaises(ConfigurationError):
            bot.scheduled("   ", exploding)

        with self.assertRaises(ConfigurationError):
            bot.scheduled((), exploding)

        with self.assertRaises(ConfigurationError):
            bot.scheduled(("0 9 * * *", ""), exploding)

        bot.scheduled("0 9 * * *", exploding)
        transport = MemoryTransport()

        self.assertEqual(
            await bot.handle_scheduled(
                ScheduledEvent(cron="0 12 * * *"),
                token="tok",
                transport=transport,
            ),
            0,
        )

        with self.assertRaises(RuntimeError):
            await bot.handle_scheduled(
                ScheduledEvent(cron="0 9 * * *"),
                token="tok",
                transport=transport,
            )

    async def test_testbot_run_scheduled_shares_state_with_commands(self) -> None:
        subs_key = DefaultStateKey[list[int]]("subscribers", [], scope=StateScope.GLOBAL)
        note_key = StateKey[str]("note")

        async def on_sub(ctx: Context, cmd: Command) -> None:
            chat_id = ctx.chat_id
            assert chat_id is not None

            subs = await ctx.state.get(subs_key)
            if chat_id not in subs:
                await ctx.state.set(subs_key, [*subs, chat_id])

            await ctx.state.set(note_key, cmd.raw_args or "Default reminder")
            await ctx.reply("Subscribed!")

        async def on_morning(ctx: ScheduledContext) -> None:
            subs = await ctx.state.get(subs_key)

            for chat_id in subs:
                note = await ctx.state.for_chat(chat_id).get(note_key)
                await ctx.messenger.send(chat_id, f"Reminder: {note}")

        bot = Bot().command("/sub", on_sub).scheduled("0 9 * * *", on_morning)
        runner = TestBot(bot)

        await runner.send_command("/sub Standup", chat_id=101)
        await runner.send_command("/sub Ship PR", chat_id=202)

        missed = await runner.run_scheduled("0 18 * * *")
        self.assertFalse(missed.handled)
        self.assertEqual(missed.replies, ())

        morning = await runner.run_scheduled("0 9 * * *")
        self.assertTrue(morning.handled)
        self.assertEqual(
            [(msg.chat_id, msg.text) for msg in morning.replies],
            [(101, "Reminder: Standup"), (202, "Reminder: Ship PR")],
        )


if __name__ == "__main__":
    unittest.main()
