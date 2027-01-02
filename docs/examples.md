# Examples

Each example assumes Python 3.12 or later and runs on Cloudflare Python Workers or locally with `TestBot`.

## Register a webhook and command menu

Call `bot.set_webhook` and `bot.sync_commands` once after deployment from an admin route or setup script:

```python
from kaepora import Bot


async def configure_bot(bot: Bot, token: str, secret: str) -> None:
    await bot.set_webhook(
        "https://my-bot.example.workers.dev/webhook",
        token=token,
        secret_token=secret,
        allowed_updates=["message", "callback_query"],
    )
    await bot.sync_commands(token=token)
```

`sync_commands` publishes every `.command()` route that specifies a `description`.

## Use multiple KV namespaces with typed keys

Bind one KV namespace as the primary `state` store and pass additional namespaces through `stores`:

```python
from typing import TypedDict

from workers import WorkerEntrypoint

from kaepora import Bot, Command, Context, KVStateStore, StateKey, StateScope


class Draft(TypedDict):
    title: str
    priority: int


DRAFT_KEY = StateKey[Draft]("draft", ttl=600)
TIMEZONE_KEY = StateKey.with_default("timezone", "UTC", scope=StateScope.USER)


async def on_tz(ctx: Context, cmd: Command) -> None:
    tz = cmd.arg(0, "UTC")
    await ctx.store("prefs").set(TIMEZONE_KEY, tz)
    await ctx.reply(f"Timezone set to {tz}.")


async def on_draft(ctx: Context, cmd: Command) -> None:
    title = cmd.raw_args or "Untitled"
    await ctx.state.set(DRAFT_KEY, Draft(title=title, priority=1))
    tz = await ctx.store("prefs").get(TIMEZONE_KEY)
    await ctx.reply(f"Saved draft ({tz}).")


bot = Bot().command("/tz", on_tz).command("/draft", on_draft)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await bot.handle_worker_request(
            request,
            token=self.env.TELEGRAM_BOT_TOKEN,
            state=KVStateStore(self.env.BOT_KV, scope=StateScope.CHAT),
            stores={"prefs": KVStateStore(self.env.PREFS_KV, scope=StateScope.USER)},
            env=self.env,
        )
```

## Build a multi-step session with Back and Cancel

`Session` stores the active step, bounded history stack, and accumulated data under one KV key. Commands run before message routes, so `/cancel` always escapes an active session:

```python
from kaepora import (
    Bot,
    Context,
    Message,
    all_of,
    at_step,
    escape_html,
    has_text,
)


async def on_new(ctx: Context) -> None:
    await ctx.session(ttl=300).goto("title")
    await ctx.reply("Enter a title, or send /cancel:")


async def on_title(ctx: Context, message: Message) -> None:
    session_state = await ctx.session(ttl=300).goto("confirm", data={"title": message.text})
    title = escape_html(str(session_state.data["title"]))
    await ctx.reply(
        f"Create <b>{title}</b>?",
        buttons=[[("Save", "session:save"), ("Back", "session:back")]],
    )


async def on_back(ctx: Context) -> None:
    session_state = await ctx.session(ttl=300).back()
    await ctx.edit(f"Back to {session_state.step}. Enter a new title:")


async def on_save(ctx: Context) -> None:
    session_state = await ctx.session().get()
    await ctx.session().clear()
    await ctx.ack("Saved!")
    await ctx.edit(f"Created {escape_html(str(session_state.data.get('title', '')))}.")


async def on_cancel(ctx: Context) -> None:
    await ctx.session().clear()
    await ctx.reply("Cancelled.")


bot = (
    Bot()
    .command("/new", on_new, description="Start a new entry")
    .command("/cancel", on_cancel, description="Cancel active session")
    .callback("session:back", on_back)
    .callback("session:save", on_save)
    .message(on_title, when=all_of(at_step("title"), has_text))
)
```

## Run slow handlers in the background

Telegram retries webhook requests that time out. When a handler calls a slow upstream API, pass `background=True` and `wait_until=self.ctx.waitUntil` so the Worker returns HTTP `200` right away:

```python
from workers import WorkerEntrypoint


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await bot.handle_worker_request(
            request,
            token=self.env.TELEGRAM_BOT_TOKEN,
            webhook_secret=self.env.TELEGRAM_WEBHOOK_SECRET,
            wait_until=self.ctx.waitUntil,
            background=True,
            env=self.env,
        )
```

## Send scheduled digests from Cloudflare Cron Triggers

Register `.scheduled()` handlers on `Bot` and forward Cloudflare's `scheduled(self, controller)` entrypoint to `bot.handle_scheduled`. Use `ctx.state.for_chat(chat_id)` to read per-chat KV keys and `ctx.messenger.send(...)` to send proactive messages:

```python
from workers import WorkerEntrypoint

from kaepora import (
    Bot,
    Command,
    Context,
    DefaultStateKey,
    KVStateStore,
    ScheduledContext,
    StateKey,
    StateScope,
    TelegramAPIError,
    escape_html,
)

SUBSCRIBERS_KEY = DefaultStateKey[list[int]]("subscribers", [], scope=StateScope.GLOBAL)
NOTE_KEY = StateKey[str]("note")


async def on_subscribe(ctx: Context, cmd: Command) -> None:
    assert ctx.chat_id is not None
    subscribers = await ctx.state.get(SUBSCRIBERS_KEY)
    if ctx.chat_id not in subscribers:
        await ctx.state.set(SUBSCRIBERS_KEY, [*subscribers, ctx.chat_id])

    await ctx.state.set(NOTE_KEY, cmd.raw_args or "Daily check-in")
    await ctx.reply("Subscribed to the 09:00 digest.")


async def on_morning_digest(ctx: ScheduledContext) -> None:
    subscribers = await ctx.state.get(SUBSCRIBERS_KEY)
    active: list[int] = []

    for chat_id in subscribers:
        note = await ctx.state.for_chat(chat_id).get(NOTE_KEY) or "Daily check-in"

        try:
            await ctx.messenger.send(chat_id, f"<b>Morning digest:</b> {escape_html(note)}")
        except TelegramAPIError as err:
            if err.error_code == 403:
                continue
            raise

        active.append(chat_id)

    await ctx.state.set(SUBSCRIBERS_KEY, active)


bot = (
    Bot()
    .command("/subscribe", on_subscribe, description="Subscribe to daily digest")
    .scheduled("0 9 * * *", on_morning_digest)
)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await bot.handle_worker_request(
            request,
            token=self.env.TELEGRAM_BOT_TOKEN,
            state=KVStateStore(self.env.BOT_KV),
            env=self.env,
        )

    async def scheduled(self, controller):
        await bot.handle_scheduled(
            controller,
            token=self.env.TELEGRAM_BOT_TOKEN,
            state=KVStateStore(self.env.BOT_KV),
            env=self.env,
        )
```

Configure the matching cron trigger in `wrangler.toml`:

```toml
[triggers]
crons = ["0 9 * * *"]
```

Test commands and cron triggers together in memory with `TestBot.run_scheduled()`:

```python
runner = TestBot(bot)
await runner.send_command("/subscribe Standup", chat_id=42)
digest = await runner.run_scheduled("0 9 * * *")
assert digest.reply.chat_id == 42
assert "Standup" in digest.reply.text
```

## Test a bot locally with TestBot

`TestBot` injects `MemoryTransport` and `MemoryStateStore` and sets `reraise=True` so handler failures raise directly in tests:

```python
import unittest

from kaepora import TestBot


class TodoSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_session_steps(self) -> None:
        runner = TestBot(bot)

        await runner.send_command("/new")
        confirm = await runner.send_message("Ship release")
        saved = await runner.click("session:save")

        self.assertEqual(confirm.reply.button_callbacks, ("session:save", "session:back"))
        self.assertEqual(saved.ack.text, "Saved!")
        self.assertIn("Ship release", saved.edit.text)
```
