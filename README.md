<p align="center">
  <img src="docs/assets/kaepora.png" width="180" alt="Kaepora pixel-art owl mascot" />
</p>

<h1 align="center">kaepora</h1>

<p align="center">
  Zero-dependency Telegram Bot SDK for Cloudflare Python Workers.
</p>

---

Define routes once at module import time and bind your bot token, webhook secret, allowlists, and KV namespaces on each request.

## Documentation

Read the guides in `docs/` for full coverage:

- [API reference](docs/api.md) lists every exported class, method, and exception.
- [Examples](docs/examples.md) shows Cloudflare Workers recipes for KV state, multi-step sessions, background tasks, and testing.

## Installation

Install from PyPI with `uv` or `pip`:

```sh
uv add kaepora
```

```sh
pip install kaepora
```

## Usage

Create a `Bot` at module top level, then forward incoming `fetch` requests to `bot.handle_worker_request`:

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

PROMPT = "Hoo hoot! Did you get all that?"
BUTTONS = [[("No", "owl:repeat"), ("Yes", "owl:done")]]


async def on_start(ctx: Context, cmd: Command) -> None:
    name = cmd.arg_opt(0).unwrap_or("traveler")
    await ctx.reply(
        f"Hello <b>{escape_html(name)}</b>. {PROMPT}",
        buttons=BUTTONS,
    )


async def on_repeat(ctx: Context, callback: Callback) -> None:
    del callback
    await ctx.edit(f"All right then, I will repeat it! {PROMPT}", buttons=BUTTONS)


async def on_done(ctx: Context, callback: Callback) -> None:
    del callback
    await ctx.ack("Hoo hoot!")
    await ctx.edit("Off you go then.")


async def on_message(ctx: Context, message: Message) -> None:
    await ctx.reply(f"Echo: {escape_html(message.text or '')}")


bot = (
    Bot()
    .command("/start", on_start, description="Start the bot")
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

Pair your Worker with a `wrangler.toml` that points `main` at your entry file and binds your KV namespace:

```toml
name = "my-telegram-bot"
main = "src/main.py"
compatibility_date = "2026-01-01"
compatibility_flags = ["python_workers"]

[[kv_namespaces]]
binding = "BOT_KV"
id = "<your-kv-namespace-id>"
```

## Handling errors

Unhandled handler exceptions route to `.on_error(handler)` or log without failing the webhook HTTP response, so Telegram does not retry broken updates in a loop.

For direct API calls that should not raise `TelegramAPIError`, use `ctx.api.call_result`:

```python
from kaepora import Err, Ok


async def notify(ctx: Context, cmd: Command) -> None:
    del cmd
    result = await ctx.api.call_result("sendMessage", {"chat_id": ctx.chat_id, "text": "Ping"})
    match result:
        case Ok(_):
            return
        case Err(api_err):
            print(api_err.error_code, api_err.description)
```

## Testing locally

Use `TestBot` to run handlers against in-memory transport and state stores without Wrangler or network calls:

```python
import unittest

from kaepora import TestBot


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_start(self) -> None:
        runner = TestBot(bot)
        await runner.send_command("/start Link")
        self.assertIn("Link", runner.replies[0]["text"])
```

Run the repository test suite from the project root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Requirements

- Python 3.12 or later.
- Zero third-party runtime dependencies.

## License

MIT. See [LICENSE](LICENSE).
