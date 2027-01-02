# kaepora

[![PyPI](https://img.shields.io/pypi/v/kaepora.svg)](https://pypi.org/project/kaepora/)
[![Python](https://img.shields.io/pypi/pyversions/kaepora.svg)](https://pypi.org/project/kaepora/)
[![License](https://img.shields.io/badge/license-MIT-blue.svg)](https://github.com/oadultradeepfield/kaepora/blob/main/LICENSE)

Hoo hoot! Zero-dependency Telegram Bot SDK for Cloudflare Python Workers.

![kaepora banner](https://raw.githubusercontent.com/oadultradeepfield/kaepora/main/docs/assets/kaepora-banner.png)

Named after Kaepora Gaebora from *Ocarina of Time*, `kaepora` runs Telegram bots on Cloudflare Python Workers with zero third-party runtime dependencies.

## Features

`kaepora` handles webhook routing, scheduled triggers, access control, KV state, and local testing:

- [x] Register `.command()`, `.callback()`, `.message()`, and `.scheduled()` handlers at import time, and bind tokens, secrets, allowlists, and KV namespaces per request.
- [x] Verify `X-Telegram-Bot-Api-Secret-Token` in constant time, enforce chat and user allowlists, and isolate update handler errors so Telegram stops retrying failed webhooks.
- [x] Store per-chat or per-user JSON in Cloudflare KV with typed `StateKey` descriptors, named stores, and single-key `Session` steps.
- [x] Send proactive messages and read KV state from Cloudflare Cron Trigger `scheduled()` handlers.
- [x] Run commands, button clicks, Cron Triggers, and state checks locally through `TestBot` with in-memory transport and storage.
- [ ] Parse typed fields for incoming photos, documents, and voice notes.
- [ ] Upload photos and documents over `multipart/form-data`, and download incoming Telegram files as bytes.
- [ ] Wrap handlers with middleware for logging and rate limits.
- [ ] Build reply keyboards with `ReplyKeyboardMarkup` and `ReplyKeyboardRemove`, and paginate multi-page inline keyboards.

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
    Command,
    Context,
    KVStateStore,
    Message,
    escape_html,
    parse_id_list,
)

SPEECH = "Hoo hoot! Did you get all that?"
BUTTONS = [[("No", "owl:repeat"), ("Yes", "owl:done")]]


async def on_start(ctx: Context, cmd: Command) -> None:
    name = cmd.arg(0, "Link")
    await ctx.reply(
        f"Hello <b>{escape_html(name)}</b>. {SPEECH}",
        buttons=BUTTONS,
    )


async def on_repeat(ctx: Context) -> None:
    await ctx.edit(f"All right then, I will repeat it! {SPEECH}", buttons=BUTTONS)


async def on_done(ctx: Context) -> None:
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

When an update handler raises an uncaught exception, `Bot` passes it to `.on_error(handler)`. If no error handler is registered and `reraise` is `False`, `Bot` logs the exception and returns HTTP `200` so Telegram stops retrying. Direct API failures raise `TelegramAPIError` with `method`, `status_code`, `error_code`, and `description`:

```python
from kaepora import Context, TelegramAPIError


async def on_error(ctx: Context, err: Exception) -> None:
    if isinstance(err, TelegramAPIError):
        print(err.method, err.error_code, err.description)
        return

    await ctx.reply("Something went wrong.")
```

## Testing

Use `TestBot` to test commands, inline callbacks, Cron Triggers, and state locally:

```python
import unittest

from kaepora import TestBot


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_start_and_repeat(self) -> None:
        runner = TestBot(bot)

        start = await runner.send_command("/start Link")
        repeat = await runner.click("owl:repeat")

        self.assertIn("Link", start.reply.text)
        self.assertIn("repeat it", repeat.edit.text)
        self.assertEqual(len(repeat.acks), 1)
```

Run the test suite from the repository root:

```sh
PYTHONPATH=src python3 -m unittest discover -s tests -v
```

## Documentation

Read the reference and recipes in `docs/`:

- [API reference](https://github.com/oadultradeepfield/kaepora/blob/main/docs/api.md) documents every public class, method, predicate, and exception.
- [Examples](https://github.com/oadultradeepfield/kaepora/blob/main/docs/examples.md) shows webhook setup, multiple KV namespaces, multi-step sessions, background execution, Cron Triggers, and testing.

## Requirements

`kaepora` requires Python 3.12 or later and has zero third-party runtime dependencies.

## License

MIT. See [LICENSE](https://github.com/oadultradeepfield/kaepora/blob/main/LICENSE).
