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
    KVStateStore,
    Message,
    StateKey,
    StateScope,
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
        todos_key = StateKey[list[_TodoItem]]("todos", default=[])
        default_prio_key = StateKey[str]("default_prio", default="normal", scope=StateScope.USER)

        async def on_set_prio(ctx: Context, cmd: Command) -> None:
            prio = cmd.arg_opt(0).map(str.lower).unwrap_or("normal")
            await ctx.store("prefs").set(default_prio_key, prio)
            await ctx.reply(f"Default priority set to <b>{escape_html(prio)}</b>")

        async def on_new(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.session(ttl=300).goto("title")
            await ctx.reply("Send the todo title:")

        async def on_title(ctx: Context, message: Message) -> None:
            default_prio = (await ctx.store("prefs").get_opt(default_prio_key)).unwrap_or("normal")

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
            items = (await ctx.state.get_opt(todos_key)).unwrap_or([])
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
            items = (await ctx.state.get_opt(todos_key)).unwrap_or([])
            if not items:
                await ctx.reply("No todos.")
                return

            lines = [f"#{i['id']} [{i['priority']}] {escape_html(i['title'])}" for i in items]
            buttons = [[(f"Done #{i['id']}", f"todo:done:{i['id']}")] for i in items]
            await ctx.reply("\n".join(lines), buttons=buttons)

        async def on_done(ctx: Context, cb: Callback) -> None:
            target_id = int(cb.params["id"])
            items = (await ctx.state.get_opt(todos_key)).unwrap_or([])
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


if __name__ == "__main__":
    unittest.main()
