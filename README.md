<p align="center">
  <img src="https://raw.githubusercontent.com/oadultradeepfield/kaepora/main/docs/assets/kaepora.png" width="160" alt="Kaepora pixel-art owl mascot" />
</p>

<h1 align="center">kaepora</h1>

<p align="center">
  Hoo hoot! A zero-dependency Telegram Bot SDK for Cloudflare Python Workers.
</p>

---

In Ocarina of Time, Kaepora Gaebora swoops in at the edge of Hyrule, delivers long speeches, and traps button-mashers with a default **"No"** button on *"Did you get all that?"*.

This library takes the useful half of that job. `kaepora` sits at Cloudflare's edge, verifies Telegram webhooks, enforces chat allowlists, manages KV state and multi-step sessions, and calls the Telegram API for you without pulling heavy frameworks into Pyodide.

## Documentation

Read the guides in `docs/` when you want the full details:

- [API reference](https://github.com/oadultradeepfield/kaepora/blob/main/docs/api.md) lists every exported class, method, predicate, and exception.
- [Examples](https://github.com/oadultradeepfield/kaepora/blob/main/docs/examples.md) covers multi-KV setups, `Session` wizards, `Option` and `Result` chaining, `wait_until` background tasks, and local testing.

## Installation

Install from PyPI with `uv` or `pip`:

```sh
uv add kaepora
```

```sh
pip install kaepora
```

## Did you get all that?

Define your routes once at module import time. Bind your bot token, webhook secret, allowlist, and KV namespaces per request inside `WorkerEntrypoint.fetch`:

```python
from workers import WorkerEntrypoint

from kaepora import (
    Bot,
    Callback,
    Command,
    Context,
    KVStateStore,
    Message,
    escape_html,
    parse_id_list,
)

SPEECH = "Hoo hoot! Did you get all that?"
TRAP_BUTTONS = [[("No", "owl:repeat"), ("Yes", "owl:done")]]


async def on_start(ctx: Context, cmd: Command) -> None:
    traveler = cmd.arg_opt(0).unwrap_or("traveler")
    await ctx.reply(
        f"Hello <b>{escape_html(traveler)}</b>. {SPEECH}",
        buttons=TRAP_BUTTONS,
    )


async def on_repeat(ctx: Context, callback: Callback) -> None:
    del callback
    await ctx.edit(f"All right then, I will repeat it! {SPEECH}", buttons=TRAP_BUTTONS)


async def on_done(ctx: Context, callback: Callback) -> None:
    del callback
    await ctx.ack("Hoo hoot!")
    await ctx.edit("Off you go then.")


async def on_message(ctx: Context, message: Message) -> None:
    await ctx.reply(f"Hoo? You said: {escape_html(message.text or '')}")


bot = (
    Bot()
    .command("/start", on_start, description="Hear the owl's wisdom")
    .callback("owl:repeat", on_repeat)
    .callback("owl:done", on_done)
    .message(on_message)
)


class Default(WorkerEntrypoint):
    async def fetch(self, request):
        return await bot.handle_worker_request(
            request,
            token=self.env.TELEGRAM_BOT_TOKEN,
            webhook_secret=self.env.TELEGRAM_WEBHOOK_SECRET,
            allowed_chats=parse_id_list(self.env.ALLOWED_CHAT_IDS),
            state=KVStateStore(self.env.BOT_KV),
            env=self.env,
        )
```

Notice `on_repeat` never calls `ctx.ack()`. By default, `kaepora` acknowledges every handled callback query automatically so Telegram's loading spinner never hangs while waiting for the owl.

Pair your Worker with a `wrangler.toml` pointing `main` at your entry file and binding `BOT_KV`:

```toml
name = "kaepora-bot"
main = "src/main.py"
compatibility_date = "2026-01-01"
compatibility_flags = ["python_workers"]

[[kv_namespaces]]
binding = "BOT_KV"
id = "<your-kv-namespace-id>"
```

## No infinite repeat loops on errors

If a webhook returns a non-200 status, Telegram retries the same broken update over and over, which is worse than accidentally hitting **"No"** on Kaepora's speech.

`kaepora` routes uncaught handler exceptions to `.on_error(handler)` (or logs them) and still returns HTTP `200` to Telegram. Only invalid HTTP methods (`405`), bad `X-Telegram-Bot-Api-Secret-Token` headers (`401`), and malformed JSON (`400`) reject the request.

When you want non-throwing API calls instead of catching `TelegramAPIError`, use `ctx.api.call_result`:

```python
from kaepora import Err, Ok


async def notify(ctx: Context, cmd: Command) -> None:
    del cmd
    result = await ctx.api.call_result("sendMessage", {"chat_id": ctx.chat_id, "text": "Hoo hoot!"})
    match result:
        case Ok(_):
            return
        case Err(api_err):
            print(api_err.error_code, api_err.description)
```

## Test before you fly

`TestBot` swaps in `MemoryTransport` and `MemoryStateStore` so you can test commands, button clicks, and multi-step sessions in milliseconds without Wrangler or a live chat:

```python
import unittest

from kaepora import TestBot


class OwlBotTests(unittest.IsolatedAsyncioTestCase):
    async def test_repeat_trap(self) -> None:
        runner = TestBot(bot)
        await runner.send_command("/start Link")
        await runner.click("owl:repeat")

        self.assertIn("Link", runner.replies[0]["text"])
        self.assertIn("repeat it", runner.edits[0]["text"])
        self.assertEqual(len(runner.acks), 1)
```

Run this repository's test suite from the project root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Requirements

- Python 3.12 or later.
- Zero third-party runtime dependencies.

## License

MIT. See [LICENSE](https://github.com/oadultradeepfield/kaepora/blob/main/LICENSE).
