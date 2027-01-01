<p align="center">
  <img src="https://raw.githubusercontent.com/oadultradeepfield/kaepora/main/docs/assets/kaepora.png" width="160" alt="Kaepora pixel-art owl mascot" />
</p>

<h1 align="center">kaepora</h1>

<p align="center">
  Zero-dependency Telegram Bot SDK for Cloudflare Python Workers.
</p>

---

Named after Kaepora Gaebora, the messenger owl from *Ocarina of Time*, `kaepora` handles Telegram webhooks at Cloudflare's edge without repeating itself or dragging heavy frameworks into Pyodide.

## Features

- **Declarative routing:** Register `.command()`, `.callback()`, and `.message()` handlers at module import time and bind tokens, secrets, allowlists, and KV namespaces per request.
- **Built-in webhook security:** Constant-time `X-Telegram-Bot-Api-Secret-Token` verification, chat and user allowlists, and a top-level error boundary that prevents Telegram retry loops.
- **Cloudflare KV state and sessions:** Typed `StateKey` descriptors, configurable `StateScope` prefixes, multiple named KV stores, and single-key `Session` step navigation.
- **Local testing with zero network calls:** `TestBot` swaps in `MemoryTransport` and `MemoryStateStore` so handlers run in `unittest` or `pytest`.

## Installation

Install from PyPI with `uv` or `pip`:

```sh
uv add kaepora
```

```sh
pip install kaepora
```

## Usage

Create a `Bot` at module top level and pass incoming requests to `bot.handle_worker_request`:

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


async def on_start(ctx: Context, cmd: Command) -> None:
    name = cmd.arg(0, "there") or "there"
    await ctx.reply(
        f"Hello <b>{escape_html(name)}</b>.",
        buttons=[[("Mark #1 done", "todo:done:1")]],
    )


async def on_done(ctx: Context, callback: Callback) -> None:
    await ctx.edit(f"Completed #{callback.params['id']}.")


async def on_message(ctx: Context, message: Message) -> None:
    await ctx.reply(f"Echo: {escape_html(message.text or '')}")


bot = (
    Bot()
    .command("/start", on_start, description="Start the bot")
    .callback("todo:done:{id}", on_done)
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

Configure `wrangler.toml` with your entry script and KV binding:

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

Unhandled handler exceptions route to `.on_error(handler)` or log when `reraise` is `False`, while the webhook still returns HTTP `200` so Telegram does not retry failing updates. Direct API failures raise `TelegramAPIError` with `method`, `status_code`, `error_code`, and `description`:

```python
from kaepora import Context, TelegramAPIError


async def on_error(ctx: Context, err: Exception) -> None:
    if isinstance(err, TelegramAPIError):
        print(err.method, err.error_code, err.description)
        return

    await ctx.reply("Something went wrong.")
```

## Testing

Use `TestBot` to test commands, inline callbacks, and KV state locally:

```python
import unittest

from kaepora import TestBot


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_and_done(self) -> None:
        runner = TestBot(bot)
        await runner.send_command("/start Ada")
        await runner.click("todo:done:1")

        self.assertEqual(runner.replies[0]["text"], "Hello <b>Ada</b>.")
        self.assertEqual(runner.edits[0]["text"], "Completed #1.")
        self.assertEqual(len(runner.acks), 1)
```

Run the test suite from the repository root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Documentation

- [API reference](https://github.com/oadultradeepfield/kaepora/blob/main/docs/api.md) documents every public class, method, predicate, and exception.
- [Examples](https://github.com/oadultradeepfield/kaepora/blob/main/docs/examples.md) covers webhook registration, multiple KV namespaces, multi-step sessions, background execution, and testing.

## Requirements

- Python 3.12 or later.
- Zero third-party runtime dependencies.

## License

MIT. See [LICENSE](https://github.com/oadultradeepfield/kaepora/blob/main/LICENSE).
