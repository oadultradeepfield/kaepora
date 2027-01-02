from __future__ import annotations

import math
import unittest
from dataclasses import dataclass
from typing import Any, cast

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
    RecordedCall,
    ScheduledContext,
    ScheduledEvent,
    StateError,
    StateKey,
    StateScope,
    StateStores,
    TelegramAPI,
    TestBot,
    TurnResult,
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

        direct_ws = ScheduledEvent(cron=" 0 9 * * * ")
        self.assertEqual(direct_ws.cron, "0 9 * * *")

    async def test_scheduled_event_direct_whitespace_matches_route(self) -> None:
        seen: list[str] = []

        async def on_morning(ctx: ScheduledContext) -> None:
            seen.append(ctx.cron)

        bot = Bot().scheduled("0 9 * * *", on_morning)
        event = ScheduledEvent(cron=" 0 9 * * * ")
        self.assertEqual(event.cron, "0 9 * * *")

        ran = await bot.handle_scheduled(event, token="tok", transport=MemoryTransport())
        self.assertEqual(ran, 1)
        self.assertEqual(seen, ["0 9 * * *"])

    async def test_scheduled_event_from_controller_edge_scheduled_times(self) -> None:
        @dataclass
        class _MixedController:
            cron: str
            scheduledTime: Any = None
            scheduled_time: Any = None

        invalid_values: tuple[Any, ...] = (
            math.nan,
            math.inf,
            -math.inf,
            True,
            False,
            "123",
        )

        for raw in invalid_values:
            event = ScheduledEvent.from_controller(
                _MixedController(cron="0 9 * * *", scheduledTime=raw)
            )
            self.assertIsNone(event.scheduled_time, f"Expected None for {raw!r}")

            fallback = ScheduledEvent.from_controller(
                _MixedController(
                    cron="0 9 * * *",
                    scheduledTime=raw,
                    scheduled_time=1_700_000_000_000,
                )
            )
            self.assertEqual(
                fallback.scheduled_time,
                1_700_000_000_000,
                f"Expected fallback for {raw!r}",
            )

        zero_event = ScheduledEvent.from_controller(
            _MixedController(cron="0 9 * * *", scheduledTime=0, scheduled_time=999)
        )
        self.assertEqual(zero_event.scheduled_time, 0)
        self.assertIs(type(zero_event.scheduled_time), int)

        float_event = ScheduledEvent.from_controller(
            _MixedController(cron="0 9 * * *", scheduledTime=1_700_000_000_000.0)
        )
        self.assertEqual(float_event.scheduled_time, 1_700_000_000_000)
        self.assertIs(type(float_event.scheduled_time), int)

    async def test_messenger_extra_ack_and_raw_call(self) -> None:
        transport = MemoryTransport()
        messenger = Messenger(
            TelegramAPI("tok", transport),
            default_parse_mode=ParseMode.HTML,
        )

        await messenger.send(1, "no extra", extra=None)
        await messenger.send(1, "empty extra", extra={})
        await messenger.send(1, "protected", extra={"protect_content": True})
        await messenger.edit(1, 10, "edit no extra", extra=None)
        await messenger.edit(1, 10, "edit empty extra", extra={})
        await messenger.edit(1, 10, "edit extra", extra={"disable_web_page_preview": True})
        self.assertTrue(await messenger.ack("cb-1"))
        self.assertTrue(await messenger.ack("cb-2", "Saved", alert=True, cache_time=5))
        await messenger.call("getMe")
        await messenger.call("close", {"force": True})

        self.assertEqual(
            transport.calls[0].payload,
            {"chat_id": 1, "text": "no extra", "parse_mode": "HTML"},
        )
        self.assertEqual(
            transport.calls[1].payload,
            {"chat_id": 1, "text": "empty extra", "parse_mode": "HTML"},
        )
        self.assertEqual(
            transport.calls[2].payload,
            {
                "chat_id": 1,
                "text": "protected",
                "parse_mode": "HTML",
                "protect_content": True,
            },
        )
        self.assertEqual(
            transport.calls[3].payload,
            {"chat_id": 1, "message_id": 10, "text": "edit no extra", "parse_mode": "HTML"},
        )
        self.assertEqual(
            transport.calls[4].payload,
            {"chat_id": 1, "message_id": 10, "text": "edit empty extra", "parse_mode": "HTML"},
        )
        self.assertEqual(
            transport.calls[5].payload,
            {
                "chat_id": 1,
                "message_id": 10,
                "text": "edit extra",
                "parse_mode": "HTML",
                "disable_web_page_preview": True,
            },
        )
        self.assertEqual(transport.calls[6].method, "answerCallbackQuery")
        self.assertEqual(transport.calls[6].payload, {"callback_query_id": "cb-1"})
        self.assertEqual(
            transport.calls[7].payload,
            {
                "callback_query_id": "cb-2",
                "text": "Saved",
                "show_alert": True,
                "cache_time": 5,
            },
        )
        self.assertEqual(transport.calls[8].method, "getMe")
        self.assertEqual(transport.calls[8].payload, {})
        self.assertEqual(transport.calls[9].method, "close")
        self.assertEqual(transport.calls[9].payload, {"force": True})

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
        untyped_bot = cast(Any, bot)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled(bad_zero_arg)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled("0 9 * * *")

        with self.assertRaises(ConfigurationError):
            bot.scheduled("   ", exploding)

        with self.assertRaises(ConfigurationError):
            bot.scheduled((), exploding)

        with self.assertRaises(ConfigurationError):
            bot.scheduled(("0 9 * * *", ""), exploding)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled(b"0 9 * * *", exploding)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled(bytearray(b"0 9 * * *"), exploding)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled([123], exploding)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled((None,), exploding)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled(exploding, None)

        with self.assertRaises(ConfigurationError):
            untyped_bot.scheduled("0 9 * * *", None)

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

    async def test_scheduled_generator_crons_and_handler_name_preservation(self) -> None:
        seen: list[str] = []

        async def my_digest_handler(ctx: ScheduledContext) -> None:
            seen.append(ctx.cron)

        cron_gen = (c for c in ("0 9 * * *", " 0 18 * * * "))
        bot = Bot().scheduled(cron_gen, my_digest_handler)
        self.assertEqual(
            getattr(bot._scheduled_routes[0].handler, "__name__", None),
            "my_digest_handler",
        )

        transport = MemoryTransport()
        self.assertEqual(
            await bot.handle_scheduled(
                ScheduledEvent(cron="0 9 * * *"),
                token="tok",
                transport=transport,
            ),
            1,
        )
        self.assertEqual(
            await bot.handle_scheduled(
                ScheduledEvent(cron="0 18 * * *"),
                token="tok",
                transport=transport,
            ),
            1,
        )
        self.assertEqual(seen, ["0 9 * * *", "0 18 * * *"])

    async def test_run_scheduled_controller_overrides_defaults_and_turn_result_generator(
        self,
    ) -> None:
        captured: list[tuple[str, int | None, Any]] = []

        async def catch_all(ctx: ScheduledContext) -> None:
            captured.append((ctx.cron, ctx.scheduled_time, ctx.controller))

        bot = Bot().scheduled(catch_all)
        runner = TestBot(bot)
        ctrl = _JsStyleController(cron="0 9 * * *", scheduledTime=1_700_000_000_000)

        res_ctrl = await runner.run_scheduled(controller=ctrl)
        self.assertTrue(res_ctrl.handled)
        self.assertEqual(captured[-1], ("0 9 * * *", 1_700_000_000_000, ctrl))

        res_override = await runner.run_scheduled("0 18 * * *", controller=ctrl)
        self.assertTrue(res_override.handled)
        self.assertEqual(captured[-1], ("0 18 * * *", 1_700_000_000_000, ctrl))

        res_time_override = await runner.run_scheduled(scheduled_time=999, controller=ctrl)
        self.assertTrue(res_time_override.handled)
        self.assertEqual(captured[-1], ("0 9 * * *", 999, ctrl))

        res_default = await runner.run_scheduled()
        self.assertTrue(res_default.handled)
        self.assertEqual(captured[-1], ("* * * * *", None, None))

        call_gen = (
            call
            for call in (
                RecordedCall("sendMessage", "u", {"chat_id": 1, "text": "hi"}),
                RecordedCall(
                    "editMessageText",
                    "u",
                    {"chat_id": 1, "message_id": 2, "text": "e"},
                ),
                RecordedCall(
                    "answerCallbackQuery",
                    "u",
                    {"callback_query_id": "cb-1", "text": "k"},
                ),
            )
        )
        turn = TurnResult.from_calls(call_gen, handled=True)
        self.assertTrue(turn.handled)
        self.assertEqual(len(turn.calls), 3)
        self.assertEqual(turn.reply.text, "hi")
        self.assertEqual(turn.edit.text, "e")
        self.assertEqual(turn.ack.text, "k")


if __name__ == "__main__":
    unittest.main()
