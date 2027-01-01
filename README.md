# telegram-sdk

`telegram-sdk` is a zero-dependency Python library for building Telegram bots on Cloudflare Python Workers.

Define routes once at module import time and bind your bot token, webhook secret, allowlists, and KV namespaces on each request.

## Documentation

Read the guides in `docs/` for full coverage:

- [API reference](docs/api.md) lists every exported class, method, and exception.
- [Examples](docs/examples.md) shows complete Cloudflare Workers recipes for KV state, multi-step sessions, background tasks, and testing.

## Installation

Install the package from a local checkout or Git URL with `uv` or `pip`:

```sh
uv add /path/to/telegram-sdk
```

```sh
pip install /path/to/telegram-sdk
```

## Usage

Create a `Bot` at module top level, then forward incoming `fetch` requests to `bot.handle_worker_request`:

```python
from workers import WorkerEntrypoint

from telegram_sdk import (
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
    name = cmd.arg_opt(0).unwrap_or("there")
    await ctx.reply(
        f"Hello <b>{escape_html(name)}</b>",
        buttons=[[("Done #1", "todo:done:1")]],
    )


async def on_done(ctx: Context, cb: Callback) -> None:
    await ctx.edit(f"Marked #{cb.params['id']} done.")


async def on_message(ctx: Context, msg: Message) -> None:
    await ctx.reply(f"Echo: {escape_html(msg.text or '')}")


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
from telegram_sdk import Err, Ok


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

from telegram_sdk import TestBot


class BotTests(unittest.IsolatedAsyncioTestCase):
    async def test_start(self) -> None:
        runner = TestBot(bot)
        await runner.send_command("/start Ada")
        self.assertEqual(runner.replies[0]["text"], "Hello <b>Ada</b>")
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
