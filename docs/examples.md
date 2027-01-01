# Examples

Each example assumes Python 3.12 or later and runs on Cloudflare Python Workers or locally with `TestBot`.

## Register a webhook and command menu

Call `bot.set_webhook` and `bot.sync_commands` once after deployment using an admin route or setup script:

```python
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

from telegram_sdk import Bot, Command, Context, KVStateStore, StateKey, StateScope


class Draft(TypedDict):
    title: str
    priority: int


DRAFT_KEY = StateKey[Draft]("draft", ttl=600)
TIMEZONE_KEY = StateKey[str]("timezone", default="UTC", scope=StateScope.USER)


async def on_tz(ctx: Context, cmd: Command) -> None:
    tz = cmd.arg_opt(0).unwrap_or("UTC")
    await ctx.store("prefs").set(TIMEZONE_KEY, tz)
    await ctx.reply(f"Timezone set to {tz}.")


async def on_draft(ctx: Context, cmd: Command) -> None:
    title = cmd.raw_args or "Untitled"
    await ctx.state.set(DRAFT_KEY, Draft(title=title, priority=1))
    tz = (await ctx.store("prefs").get_opt(TIMEZONE_KEY)).unwrap_or("UTC")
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
from telegram_sdk import (
    Bot,
    Callback,
    Command,
    Context,
    Message,
    all_of,
    at_step,
    escape_html,
    has_text,
)


async def on_new(ctx: Context, cmd: Command) -> None:
    del cmd
    await ctx.session(ttl=300).goto("title")
    await ctx.reply("Enter a title, or send /cancel:")


async def on_title(ctx: Context, message: Message) -> None:
    session_state = await ctx.session(ttl=300).goto("confirm", data={"title": message.text})
    title = escape_html(str(session_state.data["title"]))
    await ctx.reply(
        f"Create <b>{title}</b>?",
        buttons=[[("Save", "session:save"), ("Back", "session:back")]],
    )


async def on_back(ctx: Context, callback: Callback) -> None:
    del callback
    session_state = await ctx.session(ttl=300).back()
    await ctx.edit(f"Back to {session_state.step}. Enter a new title:")


async def on_save(ctx: Context, callback: Callback) -> None:
    del callback
    session_state = await ctx.session().get()
    await ctx.session().clear()
    await ctx.ack("Saved!")
    await ctx.edit(f"Created {escape_html(str(session_state.data.get('title', '')))}.")


async def on_cancel(ctx: Context, cmd: Command) -> None:
    del cmd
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

## Chain Option and Result values

Use `arg_opt`, `get_opt`, `state_opt`, `store_opt`, and `call_result` to avoid nested `if ... is not None` checks and `try` blocks:

```python
from telegram_sdk import Command, Context, Err, Ok, StateKey

LIMIT_KEY = StateKey[int]("limit", default=10)


async def on_limit(ctx: Context, cmd: Command) -> None:
    parsed = (
        cmd.arg_opt(0)
        .filter(str.isdigit)
        .map(int)
        .filter(lambda n: 1 <= n <= 100)
        .ok_or("Pass a number between 1 and 100.")
    )

    match parsed:
        case Err(message):
            await ctx.reply(message)
            return
        case Ok(value):
            await ctx.state.set(LIMIT_KEY, value)

    api_res = await ctx.api.call_result(
        "sendMessage",
        {"chat_id": ctx.chat_id, "text": f"Limit updated to {value}."},
    )
    if api_res.is_err():
        print(api_res.unwrap_err())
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

## Test a bot locally with TestBot

`TestBot` injects `MemoryTransport` and `MemoryStateStore` and sets `reraise=True` so handler failures raise directly in tests:

```python
import unittest

from telegram_sdk import MemoryStateStore, StateScope, TestBot


class TodoSessionTests(unittest.IsolatedAsyncioTestCase):
    async def test_session_steps(self) -> None:
        runner = TestBot(
            bot,
            stores={"prefs": MemoryStateStore(scope=StateScope.USER)},
        )

        await runner.send_command("/new")
        await runner.send_message("Ship release")
        await runner.click("session:save")

        self.assertEqual(runner.acks[-1]["text"], "Saved!")
        self.assertIn("Ship release", runner.edits[-1]["text"])
```
