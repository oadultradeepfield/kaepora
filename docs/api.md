# API reference

Import any public symbol from `kaepora`. You can also import from subpackages: `kaepora.bot`, `kaepora.models`, `kaepora.routing`, `kaepora.state`, and `kaepora.transport`.

## Bot

`Bot(*, parse_mode=ParseMode.HTML, bot_username=None, auto_ack=True)` registers routes and dispatches Telegram updates and Cron Trigger events.

### Registration methods

All registration methods return `self` for chaining:

- `allow_chats(chat_ids)`: Restrict handling to these chat IDs. Runtime `allowed_chats` merge with this set.
- `allow_users(user_ids)`: Restrict handling to these user IDs. Runtime `allowed_users` merge with this set.
- `command(name, handler, *, description=None)`: Register `async def handler(ctx: Context, cmd: Command)` or `async def handler(ctx: Context)`. `Bot` strips a leading `/` and lowercases `name`. Commands run before message routes.
- `callback(pattern, handler, *, when=None)`: Register `async def handler(ctx: Context, callback: Callback)` or `async def handler(ctx: Context)`. `Bot` evaluates callback routes in registration order and runs the first match. When `auto_ack` is `True`, `Bot` calls `ctx.ack()` after the handler returns unless the handler already called `ctx.ack()`.
- `message(handler, *, when=None)`: Register `async def handler(ctx: Context, message: Message)` or `async def handler(ctx: Context)`. `Bot` evaluates message routes in registration order and runs the first match.
- `scheduled(cron, handler)` or `scheduled(handler)`: Register `async def handler(ctx: ScheduledContext, event: ScheduledEvent)` or `async def handler(ctx: ScheduledContext)`. Pass a cron string or an iterable of cron strings from `wrangler.toml`, or pass only `handler` to match every Cron Trigger. All matched handlers run in registration order.
- `on_unauthorized(handler)`: Register `async def handler(ctx: Context)` for updates rejected by chat or user allowlists.
- `on_error(handler)`: Register `async def handler(ctx: Context, err: Exception)` for uncaught exceptions from update handlers.

### Execution and setup methods

Call these methods to dispatch events or configure Telegram:

- `await bot.handle_worker_request(request, *, token, webhook_secret=None, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, wait_until=None, background=False, response_factory=None)`: Validate HTTP `POST`, verify `X-Telegram-Bot-Api-Secret-Token` in constant time, parse the JSON object, and dispatch the update. This method returns `405` for non-POST requests, `401` on secret mismatch, `400` for invalid JSON or a non-object payload, and `200` after dispatch. Handlers run inline by default. Pass `background=True` and `wait_until=self.ctx.waitUntil` to return `200` before the handler completes.
- `await bot.handle_update(raw_update, *, token, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=False) -> bool`: Parse and dispatch one update dictionary. This method returns `True` when a route handles the update.
- `await bot.handle_scheduled(controller=None, *, token, transport=None, state=None, stores=None, env=None) -> int`: Dispatch a Cloudflare Cron Trigger controller, a `ScheduledEvent`, or `None` to all matched scheduled handlers. This method returns the number of executed handlers and propagates unhandled exceptions.
- `await bot.set_webhook(url, *, token, secret_token=None, allowed_updates=None, drop_pending_updates=False, transport=None) -> bool`: Call Telegram `setWebhook`.
- `await bot.sync_commands(*, token, transport=None) -> bool`: Call Telegram `setMyCommands` for every registered command that sets a non-empty `description`.

### Webhook helpers

`kaepora.bot` also exports these helpers:

- `parse_id_list(raw: str | None) -> frozenset[int]`: Parse comma-separated integer IDs from environment strings. This function raises `ConfigurationError` on non-integer tokens.
- `WebhookResponse(status, body)`: Frozen, slotted dataclass returned by `handle_worker_request` outside Cloudflare Workers.

## Context

`Bot` passes `Context` as the first argument to every update handler.

### Attributes and properties

Each `Context` exposes these attributes and read-only properties:

- `update`: Parsed `Update`.
- `chat`, `chat_id`, `user`, `user_id`, `message_id`: Optional metadata from the active message or callback query.
- `messenger`: Bound `Messenger` client for proactive or raw Telegram API calls.
- `env`: Runtime environment object passed to `handle_worker_request` or `handle_update`.
- `acked`: `True` after `ctx.ack()` succeeds.
- `state`: Primary `ScopedState`. This property raises `StateError` when no `state` store is configured.

### Methods

Use these methods to access stores and call Telegram Bot API actions:

- `store(name) -> ScopedState`: Return a named store from `stores`. This method raises `StateError` when absent.
- `session(key="__session__", *, store=None, scope=None, max_history=10, ttl=None) -> Session`: Build a single-key `Session` on the primary or named store.
- `await reply(text, *, buttons=None, parse_mode=..., reply_to_message_id=None, disable_notification=False, extra=None)`: Call `sendMessage` on `ctx.chat_id`. Pass `parse_mode=None` to disable the bot default.
- `await edit(text, *, message_id=None, buttons=None, parse_mode=..., extra=None)`: Call `editMessageText` on `message_id` or `ctx.message_id`.
- `await delete(*, message_id=None) -> bool`: Call `deleteMessage` on `message_id` or `ctx.message_id`.
- `await ack(text=None, *, alert=False, cache_time=None) -> bool`: Call `answerCallbackQuery` for the active callback query.
- `await typing(*, action="typing") -> bool`: Call `sendChatAction`.

## ScheduledContext

`Bot` passes `ScheduledContext` as the first argument to every `.scheduled()` handler. Each `ScheduledContext` exposes these attributes and methods:

- `event`: Parsed `ScheduledEvent`.
- `cron`, `scheduled_time`, `controller`: Cron metadata from `event`.
- `messenger`: Bound `Messenger` client for proactive or raw Telegram API calls.
- `env`: Runtime environment object passed to `handle_scheduled`.
- `state`: Primary unbound `ScopedState`. Use it directly with `StateScope.GLOBAL`, or call `for_chat(chat_id)` or `for_user(user_id)` to bind a scope. This property raises `StateError` when no `state` store is configured.
- `store(name) -> ScopedState`: Return a named unbound store from `stores`. This method raises `StateError` when absent.

## Messenger

`Messenger(api, *, default_parse_mode=ParseMode.HTML)` wraps a `TelegramAPI` client for high-level and raw Telegram Bot API calls:

- `await send(chat_id, text, *, buttons=None, parse_mode=..., reply_to_message_id=None, disable_notification=False, extra=None)`: Call `sendMessage`. Pass `parse_mode=None` to disable the default parse mode.
- `await edit(chat_id, message_id, text, *, buttons=None, parse_mode=..., extra=None)`: Call `editMessageText`.
- `await delete(chat_id, message_id) -> bool`: Call `deleteMessage`.
- `await ack(callback_query_id, text=None, *, alert=False, cache_time=None) -> bool`: Call `answerCallbackQuery`.
- `await typing(chat_id, *, action="typing") -> bool`: Call `sendChatAction`.
- `await call(method, payload=None)`: Call any Telegram Bot API method directly.

## Models

`ParseMode` is a `StrEnum`. The remaining models are frozen, slotted dataclasses. `User`, `Chat`, `Message`, `Callback`, and `Update` provide `from_dict` class methods:

- `ParseMode`: `ParseMode.HTML`, `ParseMode.MARKDOWN_V2`.
- `User`: `id`, `first_name`, `last_name`, `username`, `is_bot`, `language_code`, `full_name`.
- `Chat`: `id`, `type`, `title`, `username`.
- `Message`: `message_id`, `chat`, `user`, `text`, `caption`, `reply_to`, `has_photo`, `has_document`, `has_voice`, `content`, `raw`.
- `Command`: `name`, `args`, `raw_args`, `message`, `mention`, `arg(index) -> str | None`, and `arg(index, default) -> str | D`.
- `Callback`: `id`, `data`, `user`, `params`, `message`, `raw`.
- `Update`: `update_id`, `message`, `callback`, `chat`, `chat_id`, `user`, `user_id`, `message_id`, `raw`.
- `ScheduledEvent`: `cron`, `scheduled_time`, `controller`, and `ScheduledEvent.from_controller(controller)`.

## Keyboards and HTML

Build inline keyboards and escape HTML with these helpers:

- `Button.callback(text, data)`: Create an inline callback button. This method raises `CallbackDataError` when `data` is empty or exceeds `MAX_CALLBACK_DATA_BYTES`, which is `64` UTF-8 bytes.
- `Button.link(text, url)`: Create an inline URL button.
- `InlineKeyboard().row(*buttons)`: Build rows of `Button` instances or `(label, callback_data)` tuples.
- `normalize_reply_markup(buttons)`: Convert an `InlineKeyboard` or row sequences into a Telegram `reply_markup` dictionary and drop empty rows.
- `escape_html(text)`: Escape `<`, `>`, `&`, `"`, and `'` for `ParseMode.HTML`.

## Routing and predicates

Filter callback queries and messages with patterns and predicates:

- `CallbackPattern.compile(pattern)`: Match literal text, `{param}` for one colon-delimited segment, or `{*param}` for the remainder of `callback_data`. This method raises `ConfigurationError` on invalid syntax or duplicate parameter names.
- Built-in predicates for `when=`: `has_text`, `has_photo`, `has_document`, `has_voice`, `is_private`, `is_group`, `at_step(step, *, key="__session__", store=None, scope=None)`.
- Predicate combinators: `all_of(*predicates)`, `any_of(*predicates)`, `none_of(*predicates)`. All combinators accept both sync and async predicates and short-circuit.

## State and sessions

Persist scoped JSON state and multi-step sessions with these types:

- `StateScope`: `CHAT`, `USER`, `CHAT_USER`, `GLOBAL`.
- `StateKey[T](name, *, default=..., scope=None, ttl=None, encode=None, decode=None)`: Typed key descriptor that enforces static type checks on `ScopedState.get` and `ScopedState.set`.
- `StateKey.with_default(name, default, *, scope=None, ttl=None, encode=None, decode=None) -> DefaultStateKey[V]`: Factory that returns a `DefaultStateKey` so `ScopedState.get()` returns `V` instead of `V | None`.
- `DefaultStateKey[T](name, default, *, scope=None, ttl=None, encode=None, decode=None)`: Typed state key that requires `default` at construction time so `ScopedState.get()` returns `T`.
- `StateStore`: Protocol with `prefix`, `default_scope`, `get_raw`, `put_raw`, and `delete_raw`.
- `KVStateStore(kv, *, prefix="kaepora", scope=StateScope.CHAT)`: Cloudflare Workers KV adapter that forwards positive TTL values as `expirationTtl`.
- `MemoryStateStore(*, prefix="kaepora", scope=StateScope.CHAT, clock=time.monotonic)`: In-memory store with lazy TTL expiry.
- `ScopedState`: Scope-aware state view with `await get(key, default=..., *, scope=None)`, `await set(key, value, *, ttl=None, scope=None)`, `await delete(key, *, scope=None)`, `for_chat(chat_id)`, `for_user(user_id)`, and `scoped(*, chat_id=None, user_id=None)`.
- `StateStores`: Container for primary and named `ScopedState` views with `StateStores.bind(state_store=None, stores=None, *, chat_id=None, user_id=None)`, `state`, and `store(name)`.
- `Session(state, *, key="__session__", scope=None, max_history=10, ttl=None)`: Single-key session wrapper for `SessionState(step, history, data)`. `SessionState` also exposes `previous`. Call `await get()`, `await goto(step, *, data=None, merge=True)`, `await back(*, data=None, merge=True)`, or `await clear()`.

## Transport and testing

Inject custom HTTP transports or run bots in memory with these classes:

- `Transport`: Protocol with `async def post_json(url, payload) -> TransportResponse`.
- `TransportResponse(status, body)`: Frozen, slotted dataclass returned by `Transport.post_json`.
- `WorkersFetchTransport`: Cloudflare Workers transport that uses `pyodide.http.pyfetch` and falls back to `js.fetch`.
- `MemoryTransport(responder=None)`: In-memory transport that records `RecordedCall(method, url, payload)` entries in `calls`. Pass an optional `responder` of type `ResponseHandler`, which is `Callable[[str, Mapping[str, Any]], Mapping[str, Any]]`.
- `TelegramAPI(token, transport, *, base_url="https://api.telegram.org")`: JSON Bot API client with `await call(method, payload=None)`.
- `TestBot(bot, *, token="test-token", transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=True)`: Local test runner with `send_command`, `send_message`, `click`, `send_update`, `run_scheduled(cron=None, *, scheduled_time=None, controller=None)`, `calls`, `replies`, `edits`, `acks`, and `clear_calls`. Each interaction method returns a `TurnResult`. `run_scheduled` defaults `cron` to `"* * * * *"` when `controller` is omitted, or reads `cron` and `scheduled_time` from `controller` unless explicitly overridden.
- `TurnResult`: Per-turn result with `handled`, `calls`, `replies`, `edits`, `acks`, and `TurnResult.from_calls(calls, *, handled)`. The `reply`, `edit`, and `ack` properties return the last capture of each type from the turn and raise `AssertionError` when none occurred.
- `SentMessage`: Typed `sendMessage` or `editMessageText` capture with `chat_id`, `text`, `parse_mode`, `message_id`, `reply_to_message_id`, `disable_notification`, `reply_markup`, `button_labels`, `button_callbacks`, and `raw`.
- `CallbackAck`: Typed `answerCallbackQuery` capture with `callback_query_id`, `text`, `alert`, `cache_time`, and `raw`.

## Errors

All library exceptions inherit from `KaeporaError`:

- `ConfigurationError`: Invalid token, command name, callback pattern, ID list, scheduled handler or cron filter, missing Pyodide runtime, or `background=True` without `wait_until`.
- `CallbackDataError`: Empty `callback_data` or `callback_data` over `64` UTF-8 bytes.
- `StateError`: Missing state store, missing named store, missing `chat_id` or `user_id` for a scope, unsupported `StateScope`, or corrupt JSON in storage.
- `TelegramAPIError`: HTTP `400` or higher, invalid JSON, or `ok: false` from Telegram. This error exposes `method`, `status_code`, `error_code`, and `description`.
