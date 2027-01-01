from __future__ import annotations

import unittest

from telegram_sdk import (
    NOTHING,
    Bot,
    Command,
    Context,
    Err,
    MemoryTransport,
    Nothing,
    Ok,
    Option,
    Result,
    Some,
    StateKey,
    TelegramAPI,
    TelegramAPIError,
    TestBot,
    UnwrapError,
    option,
    unwrap_or_raise,
)


class OptionTests(unittest.IsolatedAsyncioTestCase):
    def test_sync_chaining_and_pattern_matching(self) -> None:
        val = (
            option("  hello  ")
            .map(str.strip)
            .filter(lambda s: len(s) > 0)
            .and_then(lambda s: Some(s.upper()))
        )

        self.assertTrue(val.is_some())
        self.assertFalse(val.is_none())
        self.assertEqual(val.unwrap(), "HELLO")
        self.assertEqual(val.expect("missing"), "HELLO")
        self.assertEqual(val.unwrap_or("fallback"), "HELLO")
        self.assertEqual(val.unwrap_or_else(lambda: "fallback"), "HELLO")
        self.assertEqual(val.to_nullable(), "HELLO")
        self.assertEqual(val.ok_or("err"), Ok("HELLO"))
        self.assertEqual(val.ok_or_else(lambda: "err"), Ok("HELLO"))

        match val:
            case Some(inner):
                self.assertEqual(inner, "HELLO")
            case Nothing():
                self.fail("Expected Some")

        empty: Option[str] = option(None)
        self.assertFalse(empty.is_some())
        self.assertTrue(empty.is_none())
        self.assertIs(empty.map(str.upper), NOTHING)
        self.assertIs(empty.filter(bool), NOTHING)
        self.assertIs(empty.and_then(lambda s: Some(len(s))), NOTHING)
        self.assertEqual(empty.or_else(lambda: Some("alt")), Some("alt"))
        self.assertEqual(empty.unwrap_or("alt"), "alt")
        self.assertEqual(empty.unwrap_or_else(lambda: "lazy"), "lazy")
        self.assertIsNone(empty.to_nullable())
        self.assertEqual(empty.ok_or("missing"), Err("missing"))
        self.assertEqual(empty.ok_or_else(lambda: "lazy_err"), Err("lazy_err"))

        with self.assertRaises(UnwrapError):
            empty.unwrap()

        with self.assertRaisesRegex(UnwrapError, "custom msg"):
            empty.expect("custom msg")

    async def test_async_chaining(self) -> None:
        async def double(x: int) -> int:
            return x * 2

        async def even_only(x: int) -> Option[int]:
            return Some(x) if x % 2 == 0 else NOTHING

        some_res = await Some(3).map_async(double)
        chained = await some_res.and_then_async(even_only)
        self.assertEqual(chained, Some(6))

        nothing_res = await NOTHING.map_async(double)
        nothing_chain = await nothing_res.and_then_async(even_only)
        self.assertIs(nothing_chain, NOTHING)


class ResultTests(unittest.IsolatedAsyncioTestCase):
    def test_sync_chaining_conversion_and_unwrapping(self) -> None:
        ok_val: Result[int, str] = Ok(10)

        chained = ok_val.map(lambda x: x + 5).and_then(lambda x: Ok(str(x))).map_err(str.upper)

        self.assertTrue(chained.is_ok())
        self.assertFalse(chained.is_err())
        self.assertEqual(chained.unwrap(), "15")
        self.assertEqual(chained.expect("must exist"), "15")
        self.assertEqual(chained.unwrap_or("0"), "15")
        self.assertEqual(chained.unwrap_or_else(lambda _: "0"), "15")
        self.assertEqual(chained.ok(), Some("15"))
        self.assertIs(chained.err(), NOTHING)
        self.assertEqual(chained.or_else(lambda _: Ok("alt")), Ok("15"))

        with self.assertRaises(UnwrapError):
            chained.unwrap_err()

        err_val: Result[int, str] = Err("bad")
        recovered = err_val.map(lambda x: x + 1).map_err(str.upper)
        self.assertTrue(recovered.is_err())
        self.assertFalse(recovered.is_ok())
        self.assertEqual(recovered.unwrap_err(), "BAD")
        self.assertEqual(recovered.unwrap_or(99), 99)
        self.assertEqual(recovered.unwrap_or_else(len), 3)
        self.assertIs(recovered.ok(), NOTHING)
        self.assertEqual(recovered.err(), Some("BAD"))
        self.assertEqual(recovered.or_else(lambda e: Ok(len(e))), Ok(3))

        with self.assertRaises(UnwrapError):
            recovered.unwrap()

        cause = ValueError("boom")
        err_exc: Result[int, ValueError] = Err(cause)

        with self.assertRaises(UnwrapError) as ctx_err:
            err_exc.expect("failed")

        self.assertIs(ctx_err.exception.__cause__, cause)

        with self.assertRaises(ValueError) as raised_err:
            unwrap_or_raise(err_exc)

        self.assertIs(raised_err.exception, cause)
        self.assertEqual(unwrap_or_raise(Ok(42)), 42)

    async def test_async_chaining(self) -> None:
        async def to_str(x: int) -> str:
            return str(x)

        async def check_non_empty(s: str) -> Result[int, str]:
            return Ok(len(s)) if s else Err("empty")

        res = await Ok(123).map_async(to_str)
        final = await res.and_then_async(check_non_empty)
        self.assertEqual(final, Ok(3))

        err_res: Result[int, str] = Err("nope")
        skipped = await err_res.map_async(to_str)
        skipped_chain = await skipped.and_then_async(check_non_empty)
        self.assertEqual(skipped_chain, Err("nope"))


class SdkErgonomicsTests(unittest.IsolatedAsyncioTestCase):
    async def test_command_state_context_and_api_option_result_helpers(self) -> None:
        tag_key = StateKey[str]("tag")
        default_key = StateKey[int]("limit", default=5)

        async def on_tag(ctx: Context, cmd: Command) -> None:
            arg_val = cmd.arg_opt(0).map(str.lower).unwrap_or("none")
            await ctx.state.set(tag_key, arg_val)

            stored = (await ctx.state.get_opt(tag_key)).map(str.upper).unwrap_or("NONE")
            limit = (await ctx.state.get_opt(default_key)).unwrap_or(0)
            has_primary = ctx.state_opt.is_some()
            has_missing_store = ctx.store_opt("missing").is_some()

            await ctx.reply(f"{stored}:{limit}:{has_primary}:{has_missing_store}")

        runner = TestBot(Bot().command("/tag", on_tag))
        await runner.send_command("/tag Hello")
        self.assertEqual(runner.replies[-1]["text"], "HELLO:5:True:False")

        await runner.send_command("/tag")
        self.assertEqual(runner.replies[-1]["text"], "NONE:5:True:False")

        failing_transport = MemoryTransport(
            responder=lambda method, payload: {
                "_status": 403,
                "ok": False,
                "error_code": 403,
                "description": "Forbidden: bot was blocked",
            }
        )

        api = TelegramAPI("tok", failing_transport)
        res = await api.call_result("sendMessage", {"chat_id": 1, "text": "hi"})
        self.assertTrue(res.is_err())
        self.assertIsInstance(res.unwrap_err(), TelegramAPIError)
        self.assertEqual(res.unwrap_err().error_code, 403)


if __name__ == "__main__":
    unittest.main()
