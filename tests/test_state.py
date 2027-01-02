from __future__ import annotations

import unittest
from typing import Any, TypedDict, assert_type, cast

from kaepora import (
    Bot,
    Callback,
    Command,
    Context,
    DefaultStateKey,
    KVStateStore,
    MemoryStateStore,
    MemoryTransport,
    Message,
    ScopedState,
    StateError,
    StateKey,
    StateScope,
    StateStores,
    TestBot,
    all_of,
    at_step,
    has_photo,
    none_of,
)


class _DraftTodo(TypedDict):
    title: str
    priority: int


class _FakeCloudflareKV:
    def __init__(self) -> None:
        self.data: dict[str, tuple[str, int | None]] = {}

    async def get(self, key: str) -> str | None:
        entry = self.data.get(key)
        return entry[0] if entry is not None else None

    async def put(
        self,
        key: str,
        value: str,
        *,
        expirationTtl: int | None = None,
    ) -> None:
        self.data[key] = (value, expirationTtl)

    async def delete(self, key: str) -> None:
        self.data.pop(key, None)


class StateAndSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_typed_state_keys_scopes_ttl_and_named_stores(self) -> None:
        now = 100.0
        primary_store = MemoryStateStore(clock=lambda: now)
        fake_kv = _FakeCloudflareKV()
        prefs_store = KVStateStore(fake_kv, prefix="prefs", scope=StateScope.USER)

        draft_key = StateKey[_DraftTodo]("draft", ttl=60)
        count_key = StateKey.with_default("count", 0)
        theme_key = StateKey.with_default("theme", "dark")
        nested_key = DefaultStateKey[dict[str, list[str]]]("nested", {"a": []})

        assert_type(count_key, DefaultStateKey[int])
        assert_type(theme_key, DefaultStateKey[str])

        async def on_save(ctx: Context, cmd: Command) -> None:
            del cmd
            count = await ctx.state.get(count_key)
            assert_type(count, int)
            nested = await ctx.state.get(nested_key)
            nested["a"].append("mutated")
            fresh_nested = await ctx.state.get(nested_key)
            self.assertEqual(fresh_nested, {"a": []})
            await ctx.state.set(count_key, count + 1)
            await ctx.state.set(draft_key, _DraftTodo(title="Ship SDK", priority=1))
            await ctx.store("prefs").set(theme_key, "light", ttl=120)
            await ctx.reply(f"count={count + 1}")

        async def on_read(ctx: Context, cmd: Command) -> None:
            del cmd
            draft = await ctx.state.get(draft_key)
            theme = await ctx.store("prefs").get(theme_key)
            count = await ctx.state.get(count_key)
            await ctx.reply(f"draft={draft} theme={theme} count={count}")

        bot = Bot().command("/save", on_save).command("/read", on_read)

        runner = TestBot(
            bot,
            state=primary_store,
            stores={"prefs": prefs_store},
        )

        save_turn = await runner.send_command("/save", chat_id=1, user_id=10)
        self.assertEqual(save_turn.reply.text, "count=1")
        self.assertIn("prefs:user:10:theme", fake_kv.data)
        self.assertEqual(fake_kv.data["prefs:user:10:theme"], ('"light"', 120))

        chat2_turn = await runner.send_command("/read", chat_id=2, user_id=10)
        self.assertEqual(chat2_turn.reply.text, "draft=None theme=light count=0")

        now += 61.0
        expired_turn = await runner.send_command("/read", chat_id=1, user_id=10)
        self.assertEqual(expired_turn.reply.text, "draft=None theme=light count=1")

    async def test_session_navigation_and_command_escape(self) -> None:
        async def on_new(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.session().goto("title")
            await ctx.reply("Enter title:")

        async def on_title(ctx: Context, message: Message) -> None:
            session_state = await ctx.session().goto("confirm", data={"title": message.text})
            await ctx.reply(
                f"Confirm {session_state.data['title']} (prev={session_state.previous})"
            )

        async def on_back(ctx: Context, callback: Callback) -> None:
            del callback
            session_state = await ctx.session().back()
            await ctx.edit(f"Back to {session_state.step} (prev={session_state.previous})")

        async def on_cancel(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.session().clear()
            await ctx.reply("Cancelled")

        bot = (
            Bot()
            .command("/new", on_new)
            .command("/cancel", on_cancel)
            .callback("session:back", on_back)
            .message(on_title, when=all_of(at_step("title"), none_of(has_photo)))
        )

        runner = TestBot(bot)

        await runner.send_command("/new")
        title_turn = await runner.send_message("Buy milk")
        self.assertEqual(title_turn.reply.text, "Confirm Buy milk (prev=title)")

        back_turn = await runner.click("session:back")
        self.assertEqual(back_turn.edit.text, "Back to title (prev=None)")

        cancel_turn = await runner.send_command("/cancel")
        self.assertEqual(cancel_turn.reply.text, "Cancelled")

        ignored_turn = await runner.send_message("Ignored text")
        self.assertFalse(ignored_turn.handled)
        self.assertEqual(ignored_turn.replies, ())

    async def test_missing_state_raises_state_error(self) -> None:
        async def needs_state(ctx: Context, cmd: Command) -> None:
            del cmd
            await ctx.state.get("x")

        bot = Bot().command("/x", needs_state)
        transport = MemoryTransport()

        with self.assertRaises(StateError):
            await bot.handle_update(
                {
                    "update_id": 1,
                    "message": {
                        "message_id": 1,
                        "chat": {"id": 1, "type": "private"},
                        "text": "/x",
                    },
                },
                token="t",
                transport=transport,
                reraise=True,
            )

    async def test_scoped_state_rescoping_helpers(self) -> None:
        store = MemoryStateStore()
        unbound = ScopedState(store)

        global_key = DefaultStateKey[list[int]]("subscribers", [], scope=StateScope.GLOBAL)
        chat_key = StateKey.with_default("title", "default", scope=StateScope.CHAT)
        user_key = StateKey.with_default("tz", "UTC", scope=StateScope.USER)
        chat_user_key = StateKey.with_default("role", "member", scope=StateScope.CHAT_USER)

        await unbound.set(global_key, [100, 200])
        self.assertEqual(await unbound.get(global_key), [100, 200])

        with self.assertRaises(StateError):
            await unbound.get(chat_key)

        with self.assertRaises(StateError):
            await unbound.get(user_key)

        await unbound.for_chat(100).set(chat_key, "Alpha")
        await unbound.for_chat(200).set(chat_key, "Beta")
        self.assertEqual(await unbound.for_chat(100).get(chat_key), "Alpha")
        self.assertEqual(await unbound.for_chat(200).get(chat_key), "Beta")

        await unbound.for_user(7).set(user_key, "Asia/Bangkok")
        self.assertEqual(await unbound.for_user(7).get(user_key), "Asia/Bangkok")

        chained = unbound.for_chat(100).for_user(7)
        await chained.set(chat_user_key, "admin")
        self.assertEqual(await unbound.for_user(7).for_chat(100).get(chat_user_key), "admin")
        self.assertEqual(
            await unbound.scoped(chat_id=100, user_id=7).get(chat_user_key),
            "admin",
        )

        # scoped() creates a fresh binding instead of carrying over previous IDs.
        reset_view = chained.scoped(chat_id=100)
        self.assertEqual(await reset_view.get(chat_key), "Alpha")

        with self.assertRaises(StateError):
            await reset_view.get(user_key)

    async def test_invalid_falsy_scope_override_raises_state_error(self) -> None:
        store = MemoryStateStore(scope=StateScope.GLOBAL)
        scoped = ScopedState(store, chat_id=1, user_id=2)
        invalid_scope = cast(Any, "")

        with self.assertRaises(StateError):
            await scoped.get("k", scope=invalid_scope)

        with self.assertRaises(StateError):
            await scoped.set("k", "v", scope=invalid_scope)

        with self.assertRaises(StateError):
            await scoped.delete("k", scope=invalid_scope)

    async def test_state_stores_copies_named_mapping_defensively(self) -> None:
        primary = ScopedState(MemoryStateStore())
        prefs = ScopedState(MemoryStateStore(prefix="prefs"))
        extra = ScopedState(MemoryStateStore(prefix="extra"))
        original: dict[str, ScopedState] = {"prefs": prefs}

        stores = StateStores(primary=primary, named=original)
        original["extra"] = extra
        del original["prefs"]

        self.assertIs(stores.state, primary)
        self.assertIs(stores.store("prefs"), prefs)
        with self.assertRaises(StateError):
            stores.store("extra")


if __name__ == "__main__":
    unittest.main()
