from __future__ import annotations

import json
import sys
import types
import unittest
from dataclasses import dataclass
from typing import Any, TypedDict
from unittest import mock

from kaepora import (
    Bot,
    Callback,
    Command,
    Context,
    DefaultStateKey,
    KVStateStore,
    Message,
    ScheduledContext,
    StateKey,
    StateScope,
    TelegramAPIError,
    WorkersFetchTransport,
    all_of,
    at_step,
    escape_html,
    has_text,
    parse_id_list,
)


class _TodoItem(TypedDict):
    id: int
    title: str
    priority: str


class _SimKV:
    def __init__(self) -> None:
        self.entries: dict[str, tuple[str, int | None]] = {}

    async def get(self, key: str) -> str | None:
        item = self.entries.get(key)
        return item[0] if item is not None else None

    async def put(self, key: str, value: str, *, expirationTtl: int | None = None) -> None:
        self.entries[key] = (value, expirationTtl)

    async def delete(self, key: str) -> None:
        self.entries.pop(key, None)


class _SimHeaders:
    def __init__(self, values: dict[str, str]) -> None:
        self._values = {k.lower(): v for k, v in values.items()}

    def get(self, name: str) -> str | None:
        return self._values.get(name.lower())


@dataclass
class _SimRequest:
    method: str
    headers: _SimHeaders
    body: str

    async def text(self) -> str:
        return self.body


@dataclass
class _SimScheduledController:
    cron: str
    scheduledTime: int
    retried: bool = True

    def noRetry(self) -> None:
        self.retried = False


@dataclass
class _SimWorkerEnv:
    TELEGRAM_BOT_TOKEN: str
    WEBHOOK_SECRET: str
    ALLOWED_CHAT_IDS: str
    BOT_KV: _SimKV
    PREFS_KV: _SimKV


class _FakePyfetchResponse:
    def __init__(self, status: int, body: str) -> None:
        self.status = status
        self._body = body

    async def string(self) -> str:
        return self._body

    async def text(self) -> str:
        return self._body


class _FakeWorkerResponse:
    def __init__(self, body: str, *, status: int = 200) -> None:
        self.body = body
        self.status = status


class _FakeJsResponse:
    def __init__(self, body: str, status: int) -> None:
        self.body = body
        self.status = status

    @classmethod
    def new(cls, body: str, *, status: int = 200) -> _FakeJsResponse:
        return cls(body, status)


def _make_module(name: str, **attrs: Any) -> types.ModuleType:
    mod = types.ModuleType(name)
    mod.__dict__.update(attrs)
    return mod


class PyodideRuntimeInteropTests(unittest.IsolatedAsyncioTestCase):
    async def test_workers_fetch_transport_uses_pyfetch(self) -> None:
        recorded: list[tuple[str, str, dict[str, str], str]] = []

        async def fake_pyfetch(
            url: str,
            *,
            method: str,
            headers: dict[str, str],
            body: str,
        ) -> _FakePyfetchResponse:
            recorded.append((url, method, headers, body))
            return _FakePyfetchResponse(200, json.dumps({"ok": True, "result": {"message_id": 1}}))

        pyodide_mod = _make_module("pyodide")
        pyodide_http = _make_module("pyodide.http", pyfetch=fake_pyfetch)

        with mock.patch.dict(
            sys.modules,
            {"pyodide": pyodide_mod, "pyodide.http": pyodide_http},
        ):
            transport = WorkersFetchTransport()
            resp = await transport.post_json(
                "https://api.telegram.org/bottok/sendMessage",
                {"chat_id": 1, "text": "hi"},
            )

        self.assertEqual(resp.status, 200)
        self.assertEqual(len(recorded), 1)
        url, method, headers, body = recorded[0]
        self.assertEqual(url, "https://api.telegram.org/bottok/sendMessage")
        self.assertEqual(method, "POST")
        self.assertEqual(headers, {"Content-Type": "application/json"})
        self.assertEqual(json.loads(body), {"chat_id": 1, "text": "hi"})

    async def test_workers_fetch_transport_falls_back_to_js_fetch(self) -> None:
        recorded: list[tuple[str, dict[str, Any]]] = []

        class _FakeObject:
            @staticmethod
            def fromEntries(items: Any) -> Any:
                return items

        def fake_to_js(value: dict[str, Any], *, dict_converter: Any) -> dict[str, Any]:
            self.assertIs(dict_converter, _FakeObject.fromEntries)
            return dict(value)

        async def fake_js_fetch(url: str, init: dict[str, Any]) -> _FakePyfetchResponse:
            recorded.append((url, init))
            return _FakePyfetchResponse(200, json.dumps({"ok": True, "result": True}))

        js_mod = _make_module("js", Object=_FakeObject, fetch=fake_js_fetch)
        pyodide_mod = _make_module("pyodide")
        pyodide_ffi = _make_module("pyodide.ffi", to_js=fake_to_js)

        with mock.patch.dict(
            sys.modules,
            {
                "pyodide": pyodide_mod,
                "pyodide.http": None,
                "pyodide.ffi": pyodide_ffi,
                "js": js_mod,
            },
        ):
            resp = await WorkersFetchTransport().post_json(
                "https://api.telegram.org/bottok/getMe",
                {},
            )

        self.assertEqual(resp.status, 200)
        self.assertEqual(len(recorded), 1)
        self.assertEqual(recorded[0][1]["method"], "POST")

    async def test_worker_response_prefers_workers_then_js(self) -> None:
        bot = Bot()
        req = _SimRequest("GET", _SimHeaders({}), "")
        workers_mod = _make_module("workers", Response=_FakeWorkerResponse)

        with mock.patch.dict(sys.modules, {"workers": workers_mod}):
            resp = await bot.handle_worker_request(req, token="tok")

        self.assertIsInstance(resp, _FakeWorkerResponse)
        self.assertEqual(resp.status, 405)

        js_mod = _make_module("js", Response=_FakeJsResponse)

        with mock.patch.dict(sys.modules, {"workers": None, "js": js_mod}):
            js_resp = await bot.handle_worker_request(req, token="tok")

        self.assertIsInstance(js_resp, _FakeJsResponse)
        self.assertEqual(js_resp.status, 405)


class EndToEndWorkerScenarioTests(unittest.IsolatedAsyncioTestCase):
    async def test_full_todo_worker_lifecycle_over_http_kv_and_pyfetch(self) -> None:
        todos_key = DefaultStateKey[list[_TodoItem]]("todos", [])
        default_prio_key = StateKey.with_default("default_prio", "normal", scope=StateScope.USER)

        async def on_set_prio(ctx: Context, cmd: Command) -> None:
            prio = cmd.arg(0, "normal").lower()
            await ctx.store("prefs").set(default_prio_key, prio)
            await ctx.reply(f"Default priority set to <b>{escape_html(prio)}</b>")

        async def on_new(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.session(ttl=300).goto("title")
            await ctx.reply("Send the todo title:")

        async def on_title(ctx: Context, message: Message) -> None:
            default_prio = await ctx.store("prefs").get(default_prio_key)

            await ctx.session(ttl=300).goto(
                "confirm",
                data={"title": message.text, "prio": default_prio},
            )

            await ctx.reply(
                f"Save <b>{escape_html(str(message.text))}</b> ({default_prio})?",
                buttons=[[("Confirm", "todo:save"), ("Back", "todo:back")]],
            )

        async def on_back(ctx: Context, callback: Callback) -> None:
            del callback
            session_state = await ctx.session(ttl=300).back()
            await ctx.edit(f"Returned to {session_state.step}. Send a new title:")

        async def on_save(ctx: Context, callback: Callback) -> None:
            del callback
            session_state = await ctx.session(ttl=300).get()
            items = await ctx.state.get(todos_key)
            next_id = len(items) + 1

            new_item: _TodoItem = {
                "id": next_id,
                "title": str(session_state.data.get("title", "")),
                "priority": str(session_state.data.get("prio", "normal")),
            }

            updated = [*items, new_item]
            await ctx.state.set(todos_key, updated)
            await ctx.session().clear()
            await ctx.ack("Saved!")
            await ctx.edit(f"Saved #{next_id}: {escape_html(new_item['title'])}")

        async def on_list(ctx: Context, cmd: Command) -> None:
            del cmd
            items = await ctx.state.get(todos_key)
            if not items:
                await ctx.reply("No todos.")
                return

            lines = [f"#{i['id']} [{i['priority']}] {escape_html(i['title'])}" for i in items]
            buttons = [[(f"Done #{i['id']}", f"todo:done:{i['id']}")] for i in items]
            await ctx.reply("\n".join(lines), buttons=buttons)

        async def on_done(ctx: Context, cb: Callback) -> None:
            target_id = int(cb.params["id"])
            items = await ctx.state.get(todos_key)
            remaining = [i for i in items if i["id"] != target_id]
            await ctx.state.set(todos_key, remaining)
            await ctx.edit(f"Completed #{target_id}. Remaining: {len(remaining)}")

        bot = (
            Bot()
            .command("/prio", on_set_prio, description="Set default priority")
            .command("/new", on_new, description="Create a todo")
            .command("/list", on_list, description="List todos")
            .callback("todo:back", on_back)
            .callback("todo:save", on_save)
            .callback("todo:done:{id}", on_done)
            .message(on_title, when=all_of(at_step("title"), has_text))
        )

        env = _SimWorkerEnv(
            TELEGRAM_BOT_TOKEN="bot-secret-token",
            WEBHOOK_SECRET="wh-secret",
            ALLOWED_CHAT_IDS="42",
            BOT_KV=_SimKV(),
            PREFS_KV=_SimKV(),
        )

        sent_api_calls: list[tuple[str, dict[str, Any]]] = []

        async def fake_pyfetch(
            url: str,
            *,
            method: str,
            headers: dict[str, str],
            body: str,
        ) -> _FakePyfetchResponse:
            del method, headers
            api_method = url.rsplit("/", maxsplit=1)[-1]
            sent_api_calls.append((api_method, json.loads(body)))
            return _FakePyfetchResponse(200, json.dumps({"ok": True, "result": True}))

        pyodide_mod = _make_module("pyodide")
        pyodide_http = _make_module("pyodide.http", pyfetch=fake_pyfetch)
        workers_mod = _make_module("workers", Response=_FakeWorkerResponse)

        async def post_webhook(
            payload: dict[str, Any],
            *,
            secret: str = "wh-secret",
        ) -> _FakeWorkerResponse:
            req = _SimRequest(
                method="POST",
                headers=_SimHeaders({"X-Telegram-Bot-Api-Secret-Token": secret}),
                body=json.dumps(payload),
            )

            resp = await bot.handle_worker_request(
                req,
                token=env.TELEGRAM_BOT_TOKEN,
                webhook_secret=env.WEBHOOK_SECRET,
                allowed_chats=parse_id_list(env.ALLOWED_CHAT_IDS),
                state=KVStateStore(env.BOT_KV),
                stores={"prefs": KVStateStore(env.PREFS_KV, scope=StateScope.USER)},
                env=env,
            )

            assert isinstance(resp, _FakeWorkerResponse)
            return resp

        def msg_update(uid: int, text: str, *, chat_id: int = 42) -> dict[str, Any]:
            return {
                "update_id": uid,
                "message": {
                    "message_id": uid,
                    "chat": {"id": chat_id, "type": "private"},
                    "from": {"id": 7, "first_name": "Ada"},
                    "text": text,
                },
            }

        def cb_update(uid: int, data: str) -> dict[str, Any]:
            return {
                "update_id": uid,
                "callback_query": {
                    "id": f"cb-{uid}",
                    "data": data,
                    "from": {"id": 7, "first_name": "Ada"},
                    "message": {
                        "message_id": 500,
                        "chat": {"id": 42, "type": "private"},
                        "text": "",
                    },
                },
            }

        with mock.patch.dict(
            sys.modules,
            {
                "pyodide": pyodide_mod,
                "pyodide.http": pyodide_http,
                "workers": workers_mod,
            },
        ):
            self.assertEqual((await post_webhook(msg_update(1, "/new"), secret="bad")).status, 401)
            self.assertEqual((await post_webhook(msg_update(2, "/new", chat_id=999))).status, 200)
            self.assertEqual(sent_api_calls, [])

            self.assertEqual((await post_webhook(msg_update(3, "/prio HIGH"))).status, 200)
            self.assertEqual((await post_webhook(msg_update(4, "/new"))).status, 200)
            self.assertEqual((await post_webhook(msg_update(5, "Draft v1"))).status, 200)
            self.assertEqual((await post_webhook(cb_update(6, "todo:back"))).status, 200)
            self.assertEqual((await post_webhook(msg_update(7, "Ship v1"))).status, 200)
            self.assertEqual((await post_webhook(cb_update(8, "todo:save"))).status, 200)
            self.assertEqual((await post_webhook(msg_update(9, "/list"))).status, 200)
            self.assertEqual((await post_webhook(cb_update(10, "todo:done:1"))).status, 200)

        methods = [m for m, _ in sent_api_calls]

        self.assertEqual(
            methods,
            [
                "sendMessage",
                "sendMessage",
                "sendMessage",
                "editMessageText",
                "answerCallbackQuery",
                "sendMessage",
                "answerCallbackQuery",
                "editMessageText",
                "sendMessage",
                "editMessageText",
                "answerCallbackQuery",
            ],
        )

        self.assertEqual(sent_api_calls[0][1]["text"], "Default priority set to <b>high</b>")
        self.assertEqual(sent_api_calls[7][1]["text"], "Saved #1: Ship v1")
        self.assertEqual(sent_api_calls[8][1]["text"], "#1 [high] Ship v1")
        self.assertEqual(sent_api_calls[9][1]["text"], "Completed #1. Remaining: 0")
        self.assertIn("kaepora:user:7:default_prio", env.PREFS_KV.entries)
        self.assertNotIn("kaepora:chat:42:__session__", env.BOT_KV.entries)

    async def test_scheduled_worker_cron_over_kv_and_pyfetch(self) -> None:
        subs_key = DefaultStateKey[list[dict[str, int]]](
            "subscribers",
            [],
            scope=StateScope.GLOBAL,
        )
        last_run_key = StateKey[int]("last_run", scope=StateScope.GLOBAL)
        tz_key = StateKey.with_default("tz", "UTC", scope=StateScope.USER)

        async def on_sub(ctx: Context, cmd: Command) -> None:
            del cmd
            assert ctx.chat_id is not None and ctx.user_id is not None
            subs = await ctx.state.get(subs_key)
            await ctx.state.set(
                subs_key,
                [*subs, {"chat_id": ctx.chat_id, "user_id": ctx.user_id}],
            )
            await ctx.reply("Subscribed.")

        async def on_tz(ctx: Context, cmd: Command) -> None:
            tz = cmd.arg(0, "UTC")
            await ctx.store("prefs").set(tz_key, tz)
            await ctx.reply(f"Timezone: {escape_html(tz)}")

        async def on_daily_digest(ctx: ScheduledContext) -> None:
            subs = await ctx.state.get(subs_key)
            active: list[dict[str, int]] = []

            for entry in subs:
                chat_id = entry["chat_id"]
                tz = await ctx.store("prefs").for_user(entry["user_id"]).get(tz_key)

                try:
                    await ctx.messenger.send(
                        chat_id,
                        f"<b>Daily digest</b> ({escape_html(tz)})",
                        buttons=[[("Open", "digest:open")]],
                    )
                except TelegramAPIError as err:
                    if err.error_code == 403:
                        continue
                    raise

                active.append(entry)

            await ctx.state.set(subs_key, active)
            if ctx.scheduled_time is not None:
                await ctx.state.set(last_run_key, ctx.scheduled_time)

        bot = (
            Bot()
            .command("/sub", on_sub)
            .command("/tz", on_tz)
            .scheduled(on_daily_digest, cron="0 9 * * *")
        )

        env = _SimWorkerEnv(
            TELEGRAM_BOT_TOKEN="bot-secret-token",
            WEBHOOK_SECRET="wh-secret",
            ALLOWED_CHAT_IDS="42,99",
            BOT_KV=_SimKV(),
            PREFS_KV=_SimKV(),
        )

        sent_api_calls: list[tuple[str, dict[str, Any]]] = []

        async def fake_pyfetch(
            url: str,
            *,
            method: str,
            headers: dict[str, str],
            body: str,
        ) -> _FakePyfetchResponse:
            del method, headers
            api_method = url.rsplit("/", maxsplit=1)[-1]
            payload = json.loads(body)
            sent_api_calls.append((api_method, payload))

            is_blocked_digest = (
                api_method == "sendMessage"
                and payload.get("chat_id") == 99
                and "digest" in payload.get("text", "")
            )

            if is_blocked_digest:
                return _FakePyfetchResponse(
                    403,
                    json.dumps(
                        {
                            "ok": False,
                            "error_code": 403,
                            "description": "Forbidden: bot was blocked by the user",
                        }
                    ),
                )

            return _FakePyfetchResponse(200, json.dumps({"ok": True, "result": True}))

        pyodide_mod = _make_module("pyodide")
        pyodide_http = _make_module("pyodide.http", pyfetch=fake_pyfetch)
        workers_mod = _make_module("workers", Response=_FakeWorkerResponse)

        async def post_webhook(uid: int, text: str, *, chat_id: int, user_id: int) -> None:
            req = _SimRequest(
                method="POST",
                headers=_SimHeaders({"X-Telegram-Bot-Api-Secret-Token": env.WEBHOOK_SECRET}),
                body=json.dumps(
                    {
                        "update_id": uid,
                        "message": {
                            "message_id": uid,
                            "chat": {"id": chat_id, "type": "private"},
                            "from": {"id": user_id, "first_name": "User"},
                            "text": text,
                        },
                    }
                ),
            )

            resp = await bot.handle_worker_request(
                req,
                token=env.TELEGRAM_BOT_TOKEN,
                webhook_secret=env.WEBHOOK_SECRET,
                allowed_chats=parse_id_list(env.ALLOWED_CHAT_IDS),
                state=KVStateStore(env.BOT_KV),
                stores={"prefs": KVStateStore(env.PREFS_KV, scope=StateScope.USER)},
                env=env,
            )

            self.assertEqual(resp.status, 200)

        with mock.patch.dict(
            sys.modules,
            {
                "pyodide": pyodide_mod,
                "pyodide.http": pyodide_http,
                "workers": workers_mod,
            },
        ):
            await post_webhook(1, "/sub", chat_id=42, user_id=7)
            await post_webhook(2, "/tz Asia/Bangkok", chat_id=42, user_id=7)
            await post_webhook(3, "/sub", chat_id=99, user_id=8)

            sent_api_calls.clear()

            unmatched = await bot.handle_scheduled(
                _SimScheduledController(cron="0 0 * * 0", scheduledTime=1_700_000_000_000),
                token=env.TELEGRAM_BOT_TOKEN,
                state=KVStateStore(env.BOT_KV),
                stores={"prefs": KVStateStore(env.PREFS_KV, scope=StateScope.USER)},
                env=env,
            )

            self.assertEqual(unmatched, 0)
            self.assertEqual(sent_api_calls, [])

            ran = await bot.handle_scheduled(
                _SimScheduledController(cron="0 9 * * *", scheduledTime=1_700_000_123_000),
                token=env.TELEGRAM_BOT_TOKEN,
                state=KVStateStore(env.BOT_KV),
                stores={"prefs": KVStateStore(env.PREFS_KV, scope=StateScope.USER)},
                env=env,
            )

            self.assertEqual(ran, 1)

        self.assertEqual(len(sent_api_calls), 2)
        self.assertEqual(sent_api_calls[0][0], "sendMessage")
        self.assertEqual(sent_api_calls[0][1]["chat_id"], 42)
        self.assertEqual(sent_api_calls[0][1]["text"], "<b>Daily digest</b> (Asia/Bangkok)")
        self.assertEqual(sent_api_calls[0][1]["parse_mode"], "HTML")
        self.assertEqual(sent_api_calls[1][1]["chat_id"], 99)
        self.assertEqual(
            json.loads(env.BOT_KV.entries["kaepora:global:subscribers"][0]),
            [{"chat_id": 42, "user_id": 7}],
        )
        self.assertEqual(
            json.loads(env.BOT_KV.entries["kaepora:global:last_run"][0]),
            1_700_000_123_000,
        )


if __name__ == "__main__":
    unittest.main()
