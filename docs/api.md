# API reference

Every public symbol is exported from `telegram_sdk`. You can also import directly from subpackages: `telegram_sdk.bot`, `telegram_sdk.models`, `telegram_sdk.routing`, `telegram_sdk.state`, `telegram_sdk.transport`, and `telegram_sdk.fp`.

## Bot

`Bot(*, parse_mode=ParseMode.HTML, bot_username=None, auto_ack=True)` registers routes declaratively and dispatches Telegram updates.

### Registration methods

All registration methods return `self` for chaining:

- `allow_chats(chat_ids)`: Restrict handling to these chat IDs. Merges with runtime `allowed_chats`.
- `allow_users(user_ids)`: Restrict handling to these user IDs. Merges with runtime `allowed_users`.
- `command(name, handler, *, description=None)`: Register a handler with signature `async def handler(ctx: Context, cmd: Command)`. Normalizes leading `/` and case. Commands run before message routes.
- `callback(pattern, handler, *, when=None)`: Register a handler with signature `async def handler(ctx: Context, cb: Callback)`. Evaluates in registration order. Auto-acknowledges the query when `auto_ack` is `True` and the handler does not call `ctx.ack()`.
- `message(handler, *, when=None)`: Register a handler with signature `async def handler(ctx: Context, msg: Message)`. Evaluates in registration order.
- `on_unauthorized(handler)`: Register `async def handler(ctx: Context)` for updates rejected by `allow_chats` or `allow_users`.
- `on_error(handler)`: Register `async def handler(ctx: Context, err: Exception)` for uncaught handler exceptions.

### Execution and setup methods

- `await bot.handle_worker_request(request, *, token, webhook_secret=None, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, wait_until=None, background=False, response_factory=None)`: Validate HTTP `POST` (returns `405` otherwise), verify `X-Telegram-Bot-Api-Secret-Token` in constant time (returns `401` on mismatch), parse the JSON object (returns `400` on invalid input), and dispatch. Runs inline by default. Pass `background=True` and `wait_until=self.ctx.waitUntil` to return `200` immediately.
- `await bot.handle_update(raw_update, *, token, transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=False) -> bool`: Parse and dispatch one update dictionary. Returns `True` when a route handles the update.
- `await bot.set_webhook(url, *, token, secret_token=None, allowed_updates=None, drop_pending_updates=False, transport=None) -> bool`: Call Telegram `setWebhook`.
- `await bot.sync_commands(*, token, transport=None) -> bool`: Call Telegram `setMyCommands` for every registered command that sets `description`.
- `parse_id_list(raw: str | None) -> frozenset[int]`: Parse comma-separated integer IDs from environment strings. Raises `ConfigurationError` on invalid tokens.

## Context

`Context` is passed as the first argument to every handler.

### Properties

- `update`: Parsed `Update`.
- `chat`, `chat_id`, `user`, `user_id`, `message_id`: Optional metadata extracted from the active message or callback query.
- `api`: Bound `TelegramAPI` client.
- `env`: Runtime environment object passed to `handle_worker_request` or `handle_update`.
- `acked`: `True` after `ctx.ack()` succeeds.
- `state`: Primary `ScopedState`. Raises `StateError` if no `state` store was passed.
- `state_opt`: `Option[ScopedState]` for non-throwing access to the primary store.

### Methods

- `store(name) -> ScopedState`: Return a named store from `stores`. Raises `StateError` if absent.
- `store_opt(name) -> Option[ScopedState]`: Non-throwing lookup for a named store.
- `flow(key="__flow__", *, store=None, scope=None, max_history=10, ttl=None) -> Flow`: Build a single-key `Flow` helper on the primary or named store.
- `await reply(text, *, buttons=None, parse_mode=..., reply_to_message_id=None, disable_notification=False, extra=None)`: Call `sendMessage` on `ctx.chat_id`. Pass `parse_mode=None` to disable the bot default.
- `await edit(text, *, message_id=None, buttons=None, parse_mode=..., extra=None)`: Call `editMessageText` on `message_id` or `ctx.message_id`.
- `await delete(*, message_id=None) -> bool`: Call `deleteMessage` on `message_id` or `ctx.message_id`.
- `await ack(text=None, *, alert=False, cache_time=None) -> bool`: Call `answerCallbackQuery` for the active callback query.
- `await typing(*, action="typing") -> bool`: Call `sendChatAction`.

## Models

All models are frozen, slotted dataclasses with `from_dict` constructors:

- `ParseMode`: `ParseMode.HTML`, `ParseMode.MARKDOWN_V2`.
- `User`: `id`, `first_name`, `last_name`, `username`, `is_bot`, `language_code`, `full_name`.
- `Chat`: `id`, `type`, `title`, `username`.
- `Message`: `message_id`, `chat`, `user`, `text`, `caption`, `reply_to`, `has_photo`, `has_document`, `has_voice`, `content`, `raw`.
- `Command`: `name`, `args`, `raw_args`, `message`, `mention`, `arg(index, default=None)`, `arg_opt(index) -> Option[str]`.
- `Callback`: `id`, `data`, `user`, `params`, `message`, `raw`.
- `Update`: `update_id`, `message`, `callback`, `chat`, `chat_id`, `user`, `user_id`, `message_id`, `raw`.

## Keyboards and HTML

- `Button.callback(text, data)`: Create an inline callback button. Raises `CallbackDataError` when `data` is empty or exceeds `MAX_CALLBACK_DATA_BYTES` (64 UTF-8 bytes).
- `Button.link(text, url)`: Create an inline URL button.
- `InlineKeyboard().row(*buttons)`: Build rows of `Button` instances or `(label, callback_data)` tuples.
- `normalize_reply_markup(buttons)`: Convert an `InlineKeyboard` or row sequences into a Telegram `reply_markup` dictionary and drop empty rows.
- `escape_html(text)`: Escape `<`, `>`, `&`, `"`, and `'` for `ParseMode.HTML`.

## Routing and predicates

- `CallbackPattern.compile(pattern)`: Match literal text, `{param}` for one colon-delimited segment, or `{*param}` for the remainder of `callback_data`. Raises `ConfigurationError` on invalid syntax or duplicate parameter names.
- Built-in predicates for `when=`: `has_text`, `has_photo`, `has_document`, `has_voice`, `is_private`, `is_group`, `in_flow(node, *, key="__flow__", store=None, scope=None)`.
- Predicate combinators: `and_(*predicates)`, `or_(*predicates)`, `not_(predicate)`. All combinators accept both sync and async predicates and short-circuit.

## State and flow

- `StateScope`: `CHAT`, `USER`, `CHAT_USER`, `GLOBAL`.
- `StateKey[T](name, default=..., scope=None, ttl=None, encode=None, decode=None)`: Typed key descriptor. Enforces static type checks on `ScopedState.get` and `ScopedState.set`.
- `KVStateStore(kv, *, prefix="tg", scope=StateScope.CHAT)`: Cloudflare Workers KV adapter. Forwards positive TTL values as `expirationTtl`.
- `MemoryStateStore(*, prefix="tg", scope=StateScope.CHAT, clock=time.monotonic)`: In-memory store with lazy TTL expiry.
- `ScopedState`: `await get(key, default=..., scope=None)`, `await get_opt(key, scope=None)`, `await set(key, value, *, ttl=None, scope=None)`, `await delete(key, *, scope=None)`.
- `Flow`: Stores `FlowSnapshot(current, history, data)` under one key. Methods: `await load()`, `await goto(node, *, data=None, merge=True)`, `await back(*, data=None, merge=True)`, `await reset()`.

## Option and Result

- `Option[T] = Some[T] | Nothing`, `NOTHING`, `option(value)`: Chain with `map`, `map_async`, `and_then`, `and_then_async`, `filter`, `or_else`, `unwrap`, `expect`, `unwrap_or`, `unwrap_or_else`, `to_nullable`, `ok_or`, and `ok_or_else`.
- `Result[T, E] = Ok[T] | Err[E]`: Chain with `map`, `map_async`, `map_err`, `and_then`, `and_then_async`, `or_else`, `unwrap`, `expect`, `unwrap_or`, `unwrap_or_else`, `unwrap_err`, `ok`, and `err`.
- `unwrap_or_raise(result)`: Return `Ok.value` or raise `Err.error` when `E` is a `BaseException`.

## Transport and testing

- `Transport`: Protocol with `async def post_json(url, payload) -> TransportResponse`.
- `WorkersFetchTransport`: Uses `pyodide.http.pyfetch` and falls back to `js.fetch`.
- `MemoryTransport(responder=None)`: In-memory fake recording `RecordedCall` entries in `.calls`.
- `TelegramAPI(token, transport, *, base_url="https://api.telegram.org")`: Exposes `await call(method, payload=None)` and `await call_result(method, payload=None) -> Result[Any, TelegramAPIError]`.
- `TestBot(bot, *, token="test-token", transport=None, state=None, stores=None, env=None, allowed_chats=None, allowed_users=None, reraise=True)`: Local test runner with `send_command`, `send_message`, `click`, `send_update`, `calls`, `replies`, `edits`, `acks`, and `clear_calls`.

## Errors

All library exceptions inherit from `TelegramSDKError`:

- `ConfigurationError`: Invalid token, command name, callback pattern, ID list, or `background=True` without `wait_until`.
- `CallbackDataError`: Empty or over-64-byte UTF-8 `callback_data`.
- `WebhookAuthError`: Reserved for custom webhook auth checks.
- `StateError`: Missing state store, missing named store, missing `chat_id` or `user_id` for a scope, or corrupt JSON in storage.
- `TelegramAPIError`: Non-2xx HTTP response, invalid JSON, or `ok: false` from Telegram. Exposes `method`, `status_code`, `error_code`, and `description`.
- `UnwrapError`: Raised by `Nothing.unwrap`, `Nothing.expect`, `Err.unwrap`, `Err.expect`, and `Ok.unwrap_err`.
