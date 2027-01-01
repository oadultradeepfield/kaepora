from __future__ import annotations

import asyncio
import json
import unittest
from collections.abc import Coroutine
from dataclasses import dataclass
from typing import Any

from kaepora import (
    Bot,
    Callback,
    CallbackPattern,
    Command,
    ConfigurationError,
    Context,
    KaeporaError,
    KVStateStore,
    MemoryStateStore,
    MemoryTransport,
    Message,
    StateError,
    StateKey,
    StateScope,
    TelegramAPI,
    TelegramAPIError,
    TestBot,
    TransportResponse,
    WorkersFetchTransport,
    all_of,
    any_of,
    at_step,
    has_document,
    has_voice,
    is_group,
    none_of,
)


class _FetchHeadersProxy:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = {k.lower(): v for k, v in values.items()}

    def get(self, name: str) -> str | None:
        return self._values.get(name.lower())


@dataclass
class _FetchRequest:
    method: str
    headers: _FetchHeadersProxy
    body: str

    async def text(self) -> str:
        return self.body


class _RawTransport:
    def __init__(self, response: TransportResponse) -> None:
        self._response = response
        self.urls: list[str] = []

    async def post_json(
        self,
        url: str,
        payload: Any,
    ) -> TransportResponse:
        del payload
        self.urls.append(url)
        return self._response


class _FakeKV:
    def __init__(self) -> None:
        self.store: dict[str, str] = {}

    async def get(self, key: str) -> str | None:
        return self.store.get(key)

    async def put(
        self,
        key: str,
        value: str,
        *,
        expirationTtl: int | None = None,
    ) -> None:
        del expirationTtl
        self.store[key] = value

    async def delete(self, key: str) -> None:
        self.store.pop(key, None)


class ConcurrencyStressTests(unittest.IsolatedAsyncioTestCase):
    async def test_concurrent_multi_chat_storm_preserves_state_isolation(self) -> None:
        counter_key = StateKey.with_default("hits", 0, scope=StateScope.CHAT)
        error_chats: list[int | None] = []
        unauth_chats: list[int | None] = []

        async def on_step(ctx: Context, cmd: Command) -> None:
            step_name = cmd.arg(0, "init")
            await ctx.session().goto(step_name, data={"owner": ctx.chat_id})
            hits = await ctx.state.get(counter_key)
            await ctx.state.set(counter_key, hits + 1)
            await ctx.reply(f"chat={ctx.chat_id}:step={step_name}:hits={hits + 1}")

        async def on_fail(ctx: Context, cmd: Command) -> None:
            del cmd
            raise ValueError(f"boom:{ctx.chat_id}")

        async def on_click(ctx: Context, callback: Callback) -> None:
            session_state = await ctx.session().get()
            await ctx.edit(
                f"chat={ctx.chat_id}:item={callback.params['id']}:step={session_state.step}"
            )

        async def on_note(ctx: Context, message: Message) -> None:
            session_state = await ctx.session().goto("done", data={"note": message.text})
            await ctx.reply(
                f"chat={ctx.chat_id}:prev={session_state.previous}:note={session_state.data['note']}"
            )

        async def on_err(ctx: Context, err: Exception) -> None:
            del err
            error_chats.append(ctx.chat_id)

        async def on_unauth(ctx: Context) -> None:
            unauth_chats.append(ctx.chat_id)

        allowed = list(range(1, 51))

        bot = (
            Bot()
            .allow_chats(allowed)
            .command("/step", on_step)
            .command("/fail", on_fail)
            .callback("item:{id}", on_click)
            .message(on_note, when=at_step("collect"))
            .on_error(on_err)
            .on_unauthorized(on_unauth)
        )

        transport = MemoryTransport()
        state = MemoryStateStore()

        async def run_chat_sequence(chat_id: int) -> None:
            runner = TestBot(
                bot,
                transport=transport,
                state=state,
                reraise=False,
            )

            await runner.send_command("/step collect", chat_id=chat_id, user_id=chat_id)

            await runner.click(
                f"item:{chat_id}",
                chat_id=chat_id,
                user_id=chat_id,
                message_id=chat_id * 10,
            )

            await runner.send_message(
                f"msg-{chat_id}",
                chat_id=chat_id,
                user_id=chat_id,
            )

            await runner.send_command("/fail", chat_id=chat_id, user_id=chat_id)

        unauth_runner = TestBot(bot, transport=transport, state=state, reraise=False)

        tasks: list[Coroutine[Any, Any, Any]] = [run_chat_sequence(cid) for cid in allowed]

        tasks.extend(
            unauth_runner.send_command("/step blocked", chat_id=cid, user_id=cid)
            for cid in range(1001, 1021)
        )

        await asyncio.gather(*tasks)

        self.assertEqual(sorted(c for c in error_chats if c is not None), allowed)

        self.assertEqual(
            sorted(c for c in unauth_chats if c is not None),
            list(range(1001, 1021)),
        )

        replies_by_chat: dict[int, list[str]] = {}
        edits_by_chat: dict[int, list[str]] = {}

        for call in transport.calls:
            if call.method == "sendMessage":
                cid = int(call.payload["chat_id"])
                replies_by_chat.setdefault(cid, []).append(str(call.payload["text"]))
            elif call.method == "editMessageText":
                cid = int(call.payload["chat_id"])
                edits_by_chat.setdefault(cid, []).append(str(call.payload["text"]))

        for chat_id in allowed:
            self.assertEqual(
                replies_by_chat[chat_id],
                [
                    f"chat={chat_id}:step=collect:hits=1",
                    f"chat={chat_id}:prev=collect:note=msg-{chat_id}",
                ],
            )

            self.assertEqual(
                edits_by_chat[chat_id],
                [f"chat={chat_id}:item={chat_id}:step=collect"],
            )


class RoutingEdgeTests(unittest.IsolatedAsyncioTestCase):
    def test_callback_pattern_validation_and_metacharacters(self) -> None:
        exact = CallbackPattern.compile("plain:key")
        self.assertEqual(exact.match("plain:key"), {})
        self.assertIsNone(exact.match("plain:key:extra"))

        strict = CallbackPattern.compile("v1.0+item:{id}")
        self.assertEqual(strict.match("v1.0+item:42"), {"id": "42"})
        self.assertIsNone(strict.match("v1X0+item:42"))
        self.assertIsNone(strict.match("v1.0+item:42:99"))

        wild = CallbackPattern.compile("path:{*rest}")
        self.assertEqual(wild.match("path:a:b:c"), {"rest": "a:b:c"})

        for bad in ("", "unclosed:{id", "extra:id}", "dup:{id}:{id}", "bad:{123}"):
            with self.assertRaises(ConfigurationError):
                CallbackPattern.compile(bad)

        with self.assertRaises(ConfigurationError):
            Bot().command("/bad-name", _noop_cmd)

        with self.assertRaises(ConfigurationError):
            Bot().command("/" + "a" * 33, _noop_cmd)

    async def test_predicate_short_circuit_and_media_filters(self) -> None:
        calls: list[str] = []

        def first_false(ctx: Context, msg: Message) -> bool:
            del ctx, msg
            calls.append("first_false")
            return False

        def first_true(ctx: Context, msg: Message) -> bool:
            del ctx, msg
            calls.append("first_true")
            return True

        def should_not_run(ctx: Context, msg: Message) -> bool:
            del ctx, msg
            calls.append("should_not_run")
            return True

        async def on_doc(ctx: Context, msg: Message) -> None:
            del msg
            await ctx.reply("doc")

        async def on_voice(ctx: Context, msg: Message) -> None:
            del msg
            await ctx.reply("voice")

        async def on_group_msg(ctx: Context, msg: Message) -> None:
            del msg
            await ctx.reply("group")

        bot = (
            Bot()
            .message(on_doc, when=all_of(first_false, should_not_run))
            .message(on_doc, when=has_document)
            .message(on_voice, when=has_voice)
            .message(on_group_msg, when=any_of(first_true, should_not_run))
            .message(on_group_msg, when=is_group)
        )

        runner = TestBot(bot)
        doc_turn = await runner.send_message(document=True)
        self.assertEqual(doc_turn.reply.text, "doc")
        self.assertEqual(calls, ["first_false"])

        calls.clear()
        voice_turn = await runner.send_message(voice=True)
        self.assertEqual(voice_turn.reply.text, "voice")

        calls.clear()
        group_turn = await runner.send_message("hi", chat_type="supergroup")
        self.assertEqual(group_turn.reply.text, "group")
        self.assertEqual(calls, ["first_false", "first_true"])

        # Verify none_of short-circuits across multiple predicates
        calls.clear()
        none_bot = Bot().message(on_doc, when=none_of(first_true, should_not_run))
        self.assertFalse(await TestBot(none_bot).send_message("skip"))
        self.assertEqual(calls, ["first_true"])


class StateAndSessionEdgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_falsy_values_custom_codecs_scopes_and_errors(self) -> None:
        raw_kv = _FakeKV()
        kv_store = KVStateStore(raw_kv, prefix="", scope=StateScope.CHAT_USER)

        tags_key = StateKey[set[int]](
            "tags",
            default=set(),
            encode=lambda s: sorted(s),
            decode=lambda v: set(v),
        )

        zero_key = StateKey[int]("zero", default=99)
        flag_key = StateKey[bool]("flag", default=True)
        global_key = StateKey[str]("banner", scope=StateScope.GLOBAL)

        async def on_check(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.state.set(zero_key, 0)
            await ctx.state.set(flag_key, False)
            await ctx.state.set(tags_key, {3, 1, 2})
            await ctx.state.set(global_key, "hello")

            self.assertEqual(await ctx.state.get(zero_key), 0)
            self.assertIs(await ctx.state.get(flag_key), False)
            self.assertEqual(await ctx.state.get(tags_key), {1, 2, 3})
            self.assertEqual(await ctx.state.get(global_key), "hello")

            await ctx.state.delete(global_key)
            self.assertIsNone(await ctx.state.get(global_key))
            self.assertEqual(await ctx.state.get(global_key, "fallback"), "fallback")

        bot = Bot().command("/check", on_check)
        runner = TestBot(bot, state=kv_store)
        await runner.send_command("/check", chat_id=5, user_id=9)

        self.assertIn("chat:5:user:9:zero", raw_kv.store)
        self.assertNotIn("global:banner", raw_kv.store)

        raw_kv.store["chat:5:user:9:bad"] = "{corrupt"

        async def on_bad(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.state.get("bad")

        bad_runner = TestBot(Bot().command("/bad", on_bad), state=kv_store)

        with self.assertRaises(StateError):
            await bad_runner.send_command("/bad", chat_id=5, user_id=9)

        with self.assertRaises(ValueError):
            StateKey[str]("")

        with self.assertRaises(ValueError):
            StateKey[str]("x", ttl=0)

        with self.assertRaises(ValueError):
            KVStateStore(None)

        with self.assertRaises(ValueError):
            await kv_store.put_raw("k", "v", ttl=-1)

        mem = MemoryStateStore()

        with self.assertRaises(ValueError):
            await mem.put_raw("k", "v", ttl=0)

    async def test_session_history_bounds_merge_false_and_corrupt_recovery(self) -> None:
        store = MemoryStateStore()

        async def on_run(ctx: Context, cmd: Command) -> None:
            del cmd
            session = ctx.session(max_history=3)

            for i in range(6):
                await session.goto(f"s{i}", data={"k": i})

            state = await session.goto("s5", data={"only": True}, merge=False)
            self.assertEqual(state.step, "s5")
            self.assertEqual(state.history, ("s2", "s3", "s4"))
            self.assertEqual(state.data, {"only": True})

            for expected in ("s4", "s3", "s2", None, None):
                state = await session.back()
                self.assertEqual(state.step, expected)

            zero_session = ctx.session(key="zero", max_history=0)
            await zero_session.goto("a")
            zero_state = await zero_session.goto("b")
            self.assertEqual(zero_state.history, ())

            await ctx.state.set("corrupt_session", "not-a-mapping")
            recovered = await ctx.session(key="corrupt_session").get()
            self.assertIsNone(recovered.step)
            self.assertEqual(recovered.history, ())

        runner = TestBot(Bot().command("/run", on_run), state=store)
        await runner.send_command("/run")


class ContextTransportAndWorkerEdgeTests(unittest.IsolatedAsyncioTestCase):
    async def test_context_guards_and_options(self) -> None:
        async def on_cmd(ctx: Context, cmd: Command) -> None:
            del cmd

            await ctx.reply(
                "hi",
                reply_to_message_id=5,
                disable_notification=True,
                extra={"disable_web_page_preview": True},
            )

            await ctx.edit("edited", message_id=5)
            await ctx.delete()
            await ctx.delete(message_id=5)

            with self.assertRaises(KaeporaError):
                await ctx.ack()

            with self.assertRaises(StateError):
                ctx.store("missing")

        runner = TestBot(Bot().command("/go", on_cmd))
        turn = await runner.send_command("/go")

        self.assertEqual(turn.reply.reply_to_message_id, 5)
        self.assertTrue(turn.reply.disable_notification)
        self.assertTrue(turn.reply.raw["disable_web_page_preview"])
        self.assertEqual(turn.edit.message_id, 5)

        delete_calls = [c for c in turn.calls if c.method == "deleteMessage"]
        self.assertEqual(len(delete_calls), 2)

        with self.assertRaises(AssertionError):
            _ = turn.ack

        async def on_inline(ctx: Context, cb: Callback) -> None:
            del cb

            with self.assertRaises(KaeporaError):
                await ctx.reply("nope")

            with self.assertRaises(KaeporaError):
                await ctx.edit("nope")

            with self.assertRaises(KaeporaError):
                await ctx.delete()

            with self.assertRaises(StateError):
                await ctx.state.get("x", scope=StateScope.CHAT)

        bot = Bot(auto_ack=False).callback("inline", on_inline)
        transport = MemoryTransport()

        handled = await bot.handle_update(
            {
                "update_id": 1,
                "callback_query": {
                    "id": "cb-1",
                    "data": "inline",
                    "from": {"id": 1, "first_name": "A"},
                },
            },
            token="tok",
            transport=transport,
            state=MemoryStateStore(),
            reraise=True,
        )

        self.assertTrue(handled)
        self.assertEqual(transport.calls, [])

    async def test_api_transport_and_worker_edge_cases(self) -> None:
        with self.assertRaises(ConfigurationError):
            TelegramAPI("", MemoryTransport())

        with self.assertRaises(ConfigurationError):
            await WorkersFetchTransport().post_json("https://example.com", {})

        bad_json = TelegramAPI("tok", _RawTransport(TransportResponse(502, "<html>")))

        with self.assertRaises(TelegramAPIError):
            await bad_json.call("getMe")

        non_obj = TelegramAPI("tok", _RawTransport(TransportResponse(200, "[]")))

        with self.assertRaises(TelegramAPIError):
            await non_obj.call("getMe")

        slash_transport = _RawTransport(
            TransportResponse(200, json.dumps({"ok": True, "result": {"id": 1}}))
        )

        api = TelegramAPI("tok", slash_transport, base_url="https://api.example.com/")
        self.assertEqual(await api.call("getMe"), {"id": 1})
        self.assertEqual(slash_transport.urls, ["https://api.example.com/bottok/getMe"])

        bot = Bot().allow_chats([1]).allow_users([2]).command("/ok", _noop_cmd)
        transport = MemoryTransport()

        resp = await bot.handle_worker_request(
            _FetchRequest(
                "POST",
                _FetchHeadersProxy({"X-Telegram-Bot-Api-Secret-Token": "sec"}),
                "[]",
            ),
            token="tok",
            webhook_secret="sec",
            transport=transport,
            response_factory=lambda code, body: (code, body),
        )

        self.assertEqual(resp, (400, "Invalid Update Payload"))

        blocked = await bot.handle_update(
            {
                "update_id": 2,
                "message": {
                    "message_id": 1,
                    "chat": {"id": 1, "type": "private"},
                    "from": {"id": 999, "first_name": "X"},
                    "text": "/ok",
                },
            },
            token="tok",
            transport=transport,
        )

        self.assertFalse(blocked)

        unknown = await bot.handle_update(
            {"update_id": 3, "my_chat_member": {}},
            token="tok",
            transport=transport,
        )

        self.assertFalse(unknown)


async def _noop_cmd(ctx: Context, cmd: Command) -> None:
    del ctx, cmd


if __name__ == "__main__":
    unittest.main()
