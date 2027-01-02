# API reference

Every public symbol is exported from `kaepora`. You can also import directly from subpackages: `kaepora.bot`, `kaepora.models`, `kaepora.routing`, `kaepora.state`, and `kaepora.transport`.

## Bot

`Bot(*, parse_mode=ParseMode.HTML, bot_username=None, auto_ack=True)` registers routes declaratively and dispatches Telegram updates.

### Registration methods

All registration methods return `self` for chaining:

- `allow_chats(chat_ids)`: Restrict handling to these chat IDs. Merges with runtime `allowed_chats`.
- `allow_users(user_ids)`: Restrict handling to these user IDs. Merges with runtime `allowed_users`.
- `command(name, handler, *, description=None)`: Register `async def handler(ctx: Context, cmd: Command)` or `async def handler(ctx: Context)`. Normalizes leading `/` and case. Commands run before message routes.
- `callback(pattern, handler, *, when=None)`: Register `async def handler(ctx: Context, callback: Callback)` or `async def handler(ctx: Context)`. Evaluates in registration order. Auto-acknowledges the query when `auto_ack` is `True` and the handler does not call `ctx.ack()`.
- `message(handler, *, when=None)`: Register `async def handler(ctx: Context, message: Message)` or `async def handler(ctx: Context)`. Evaluates in registration order.
- `scheduled(cron, handler)` / `scheduled(handler)`: Register `async def handler(ctx: ScheduledContext, event: ScheduledEvent)` or `async def handler(ctx: ScheduledContext)`. Pass a cron string or iterable of cron strings matching `wrangler.toml`, or pass only `handler` to match every Cron Trigger. All matching handlers run in registration order.
- `on_unauthorized(handler)`: Register `async def handler(ctx: Context)` for updates rejected by `allow_chats` or `allow_users`.
- `on_error(handler)`: Register `async def handler(ctx: Context, err: Exception)` for uncaught handler exceptions.

### Execution and setup methods

Call these methods to dispatch updates or register your bot with Telegram:

- `await bot.handle_worker_request(request, *, token, webhook_secret=None, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, wait_until=None, background=False, response_factory=None)`: Validate HTTP `POST`, verify `X-Telegram-Bot-Api-Secret-Token` in constant time, parse the JSON object, and dispatch the update. Returns `405` for non-POST requests, `401` on secret mismatch, `400` for invalid JSON, and `200` after dispatch. Runs inline by default. Pass `background=True` and `wait_until=self.ctx.waitUntil` to return `200` before the handler completes.
- `await bot.handle_update(raw_update, *, token, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=False) -> bool`: Parse and dispatch one update dictionary. Returns `True` when a route handles the update.
- `await bot.handle_scheduled(controller=None, *, token, transport=None, state=None, stores=None, env=None) -> int`: Dispatch a Cloudflare Cron Trigger controller (or `ScheduledEvent`) to all matching scheduled handlers. Returns the number of handlers executed and lets unhandled exceptions propagate.
- `await bot.set_webhook(url, *, token, secret_token=None, allowed_updates=None, drop_pending_updates=False, transport=None) -> bool`: Call Telegram `setWebhook`.
- `await bot.sync_commands(*, token, transport=None) -> bool`: Call Telegram `setMyCommands` for every registered command that sets `description`.
- `parse_id_list(raw: str | None) -> frozenset[int]`: Parse comma-separated integer IDs from environment strings. Raises `ConfigurationError` on invalid tokens.
- `WebhookResponse(status, body)`: Frozen, slotted dataclass returned by `handle_worker_request` outside Cloudflare Workers.

## Context

`Bot` passes `Context` as the first argument to every handler.

### Attributes and properties

Each `Context` exposes these attributes and read-only properties:

- `update`: Parsed `Update`.
- `chat`, `chat_id`, `user`, `user_id`, `message_id`: Optional metadata extracted from the active message or callback query.
- `messenger`: Bound `Messenger` client for proactive or raw Telegram API calls.
- `env`: Runtime environment object passed to `handle_worker_request` or `handle_update`.
- `acked`: `True` after `ctx.ack()` succeeds.
- `state`: Primary `ScopedState`. Raises `StateError` if no `state` store is configured.

### Methods

Use these methods to access stores and send Telegram API actions:

- `store(name) -> ScopedState`: Return a named store from `stores`. Raises `StateError` if absent.
- `session(key="__session__", *, store=None, scope=None, max_history=10, ttl=None) -> Session`: Build a single-key `Session` on the primary or named store.
- `await reply(text, *, buttons=None, parse_mode=..., reply_to_message_id=None, disable_notification=False, extra=None)`: Call `sendMessage` on `ctx.chat_id`. Pass `parse_mode=None` to disable the bot default.
- `await edit(text, *, message_id=None, buttons=None, parse_mode=..., extra=None)`: Call `editMessageText` on `message_id` or `ctx.message_id`.
- `await delete(*, message_id=None) -> bool`: Call `deleteMessage` on `message_id` or `ctx.message_id`.
- `await ack(text=None, *, alert=False, cache_time=None) -> bool`: Call `answerCallbackQuery` for the active callback query.
- `await typing(*, action="typing") -> bool`: Call `sendChatAction`.

## ScheduledContext

`Bot` passes `ScheduledContext` as the first argument to every `.scheduled()` handler.

- `event`: Parsed `ScheduledEvent`.
- `cron`, `scheduled_time`, `controller`: Cron metadata exposed from `event`.
- `messenger`: Bound `Messenger` client for sending proactive messages or raw API calls.
- `env`: Runtime environment object passed to `handle_scheduled`.
- `state`: Primary unbound `ScopedState` (works directly with `StateScope.GLOBAL`, or call `.for_chat(chat_id)` / `.for_user(user_id)`). Raises `StateError` if unconfigured.
- `store(name) -> ScopedState`: Return a named unbound store from `stores`. Raises `StateError` if absent.

## Messenger

`Messenger(api, *, default_parse_mode=ParseMode.HTML)` wraps a `TelegramAPI` client for high-level and raw Telegram Bot API calls:

- `await send(chat_id, text, *, buttons=None, parse_mode=..., reply_to_message_id=None, disable_notification=False, extra=None)`: Call `sendMessage`. Pass `parse_mode=None` to disable the default parse mode.
- `await edit(chat_id, message_id, text, *, buttons=None, parse_mode=..., extra=None)`: Call `editMessageText`.
- `await delete(chat_id, message_id) -> bool`: Call `deleteMessage`.
- `await ack(callback_query_id, text=None, *, alert=False, cache_time=None) -> bool`: Call `answerCallbackQuery`.
- `await typing(chat_id, *, action="typing") -> bool`: Call `sendChatAction`.
- `await call(method, payload=None)`: Invoke any Telegram Bot API method directly.

## Models

`ParseMode` is a `StrEnum`. The remaining event models are frozen, slotted dataclasses (`User`, `Chat`, `Message`, `Callback`, and `Update` expose `from_dict` constructors):

- `ParseMode`: `ParseMode.HTML`, `ParseMode.MARKDOWN_V2`.
- `User`: `id`, `first_name`, `last_name`, `username`, `is_bot`, `language_code`, `full_name`.
- `Chat`: `id`, `type`, `title`, `username`.
- `Message`: `message_id`, `chat`, `user`, `text`, `caption`, `reply_to`, `has_photo`, `has_document`, `has_voice`, `content`, `raw`.
- `Command`: `name`, `args`, `raw_args`, `message`, `mention`, `arg(index)` returning `str | None`, and `arg(index, default)` returning `str | D`.
- `Callback`: `id`, `data`, `user`, `params`, `message`, `raw`.
- `Update`: `update_id`, `message`, `callback`, `chat`, `chat_id`, `user`, `user_id`, `message_id`, `raw`.
- `ScheduledEvent`: `cron`, `scheduled_time`, `controller`, and `ScheduledEvent.from_controller(controller)`.

## Keyboards and HTML

Build inline keyboards and escape HTML with these helpers:

- `Button.callback(text, data)`: Create an inline callback button. Raises `CallbackDataError` when `data` is empty or exceeds `MAX_CALLBACK_DATA_BYTES`, which is `64` UTF-8 bytes.
- `Button.link(text, url)`: Create an inline URL button.
- `InlineKeyboard().row(*buttons)`: Build rows of `Button` instances or `(label, callback_data)` tuples.
- `normalize_reply_markup(buttons)`: Convert an `InlineKeyboard` or row sequences into a Telegram `reply_markup` dictionary and drop empty rows.
- `escape_html(text)`: Escape `<`, `>`, `&`, `"`, and `'` for `ParseMode.HTML`.

## Routing and predicates

Filter callback queries and messages with patterns and predicates:

- `CallbackPattern.compile(pattern)`: Match literal text, `{param}` for one colon-delimited segment, or `{*param}` for the remainder of `callback_data`. Raises `ConfigurationError` on invalid syntax or duplicate parameter names.
- Built-in predicates for `when=`: `has_text`, `has_photo`, `has_document`, `has_voice`, `is_private`, `is_group`, `at_step(step, *, key="__session__", store=None, scope=None)`.
- Predicate combinators: `all_of(*predicates)`, `any_of(*predicates)`, `none_of(*predicates)`. All combinators accept both sync and async predicates and short-circuit.

## State and sessions

Persist scoped JSON state and multi-step sessions with these types:

- `StateScope`: `CHAT`, `USER`, `CHAT_USER`, `GLOBAL`.
- `StateKey[T](name, *, default=..., scope=None, ttl=None, encode=None, decode=None)`: Typed key descriptor. Enforces static type checks on `ScopedState.get` and `ScopedState.set`.
- `StateKey.with_default(name, default, *, scope=None, ttl=None, encode=None, decode=None) -> DefaultStateKey[V]`: Build a `DefaultStateKey` with a required default so `ScopedState.get()` returns `V` instead of `V | None`.
- `DefaultStateKey[T](name, default, *, scope=None, ttl=None, encode=None, decode=None)`: `StateKey` subclass that requires `default` at construction time.
- `StateStore`: Protocol with `prefix`, `default_scope`, `get_raw`, `put_raw`, and `delete_raw`.
- `KVStateStore(kv, *, prefix="kaepora", scope=StateScope.CHAT)`: Cloudflare Workers KV adapter. Forwards positive TTL values as `expirationTtl`.
- `MemoryStateStore(*, prefix="kaepora", scope=StateScope.CHAT, clock=time.monotonic)`: In-memory store with lazy TTL expiry.
- `ScopedState`: `await get(key, default=..., *, scope=None)`, `await set(key, value, *, ttl=None, scope=None)`, `await delete(key, *, scope=None)`, `for_chat(chat_id)`, `for_user(user_id)`, `scoped(*, chat_id=None, user_id=None)`.
- `StateStores`: Lookup container holding primary and named `ScopedState` views. Exposes `StateStores.bind(state_store=None, stores=None, *, chat_id=None, user_id=None)`, `.state`, and `.store(name)`.
- `Session`: Stores `SessionState(step, history, data)` (with `.previous`) under one key. Methods: `await get()`, `await goto(step, *, data=None, merge=True)`, `await back(*, data=None, merge=True)`, `await clear()`.

## Transport and testing

Inject custom HTTP transports or run bots in memory with these classes:

- `Transport`: Protocol with `async def post_json(url, payload) -> TransportResponse`.
- `TransportResponse(status, body)`: Frozen, slotted dataclass returned by `Transport.post_json`.
- `WorkersFetchTransport`: Uses `pyodide.http.pyfetch` and falls back to `js.fetch`.
- `MemoryTransport(responder=None)`: In-memory transport that records `RecordedCall(method, url, payload)` entries in `.calls`. Accepts an optional `ResponseHandler` (`Callable[[str, Mapping[str, Any]], Mapping[str, Any]]`).
- `TelegramAPI(token, transport, *, base_url="https://api.telegram.org")`: Exposes `await call(method, payload=None)`.
- `TestBot(bot, *, token="test-token", transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=True)`: Local test runner with `send_command`, `send_message`, `click`, `send_update`, `run_scheduled`, `calls`, `replies`, `edits`, `acks`, and `clear_calls`. Each interaction method returns a `TurnResult`.
- `TurnResult`: Per-turn result exposing `handled`, `calls`, `replies`, `edits`, `acks`, `TurnResult.from_calls(calls, *, handled)`, and single-item helpers `reply`, `edit`, and `ack` that raise `AssertionError` when none occurred in that turn.
- `SentMessage`: Typed `sendMessage` or `editMessageText` capture exposing `chat_id`, `text`, `parse_mode`, `message_id`, `reply_to_message_id`, `disable_notification`, `reply_markup`, `button_labels`, `button_callbacks`, and `raw`.
- `CallbackAck`: Typed `answerCallbackQuery` capture exposing `callback_query_id`, `text`, `alert`, `cache_time`, and `raw`.

## Errors

All library exceptions inherit from `KaeporaError`:

- `ConfigurationError`: Invalid token, command name, callback pattern, ID list, or `background=True` without `wait_until`.
- `CallbackDataError`: Empty or over-64-byte UTF-8 `callback_data`.
- `StateError`: Missing state store, missing named store, missing `chat_id` or `user_id` for a scope, or corrupt JSON in storage.
- `TelegramAPIError`: Non-2xx HTTP response, invalid JSON, or `ok: false` from Telegram. Exposes `method`, `status_code`, `error_code`, and `description`.
