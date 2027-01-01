from __future__ import annotations

import unittest

from telegram_sdk import (
    Button,
    CallbackDataError,
    Command,
    InlineKeyboard,
    Update,
    escape_html,
    normalize_reply_markup,
)


class ModelAndKeyboardEdgeTests(unittest.TestCase):
    def test_models_edge_cases(self) -> None:
        update = Update.from_dict(
            {
                "update_id": 5,
                "edited_message": {
                    "message_id": 12,
                    "chat": {"id": -1001, "type": "channel", "title": "News"},
                    "caption": "cap",
                    "reply_to_message": {
                        "message_id": 11,
                        "chat": {"id": -1001, "type": "channel"},
                        "from": {
                            "id": 7,
                            "first_name": "Ada",
                            "last_name": "Lovelace",
                        },
                        "text": "orig",
                    },
                },
            }
        )

        self.assertIsNotNone(update.message)
        assert update.message is not None
        self.assertEqual(update.chat_id, -1001)
        self.assertIsNone(update.user_id)
        self.assertEqual(update.message.content, "cap")
        assert update.message.reply_to is not None
        assert update.message.reply_to.user is not None
        self.assertEqual(update.message.reply_to.user.full_name, "Ada Lovelace")

        inline_cb = Update.from_dict(
            {
                "update_id": 6,
                "callback_query": {
                    "id": "cb-inline",
                    "data": "x",
                    "from": {"id": 9, "first_name": "Grace"},
                },
            }
        )

        self.assertIsNone(inline_cb.chat_id)
        self.assertIsNone(inline_cb.message_id)
        self.assertEqual(inline_cb.user_id, 9)
        assert inline_cb.user is not None
        self.assertEqual(inline_cb.user.full_name, "Grace")

        cmd = Command(
            name="tag",
            args=("a", "b"),
            raw_args="a b",
            message=update.message,
        )

        self.assertEqual(cmd.arg(0), "a")
        self.assertEqual(cmd.arg(-1), "b")
        self.assertEqual(cmd.arg(5, "fallback"), "fallback")
        self.assertIsNone(cmd.arg(-5))

    def test_keyboard_boundaries_and_validation(self) -> None:
        self.assertEqual(Button.callback("Exact64", "a" * 64).callback_data, "a" * 64)

        self.assertEqual(
            Button.callback("Emoji64", "\U0001f525" * 16).callback_data,
            "\U0001f525" * 16,
        )

        with self.assertRaises(ValueError):
            Button.callback("", "ok")

        with self.assertRaises(ValueError):
            Button(text="Both", callback_data="x", url="https://example.com")

        with self.assertRaises(ValueError):
            Button(text="Neither")

        with self.assertRaises(CallbackDataError):
            Button.callback("EmptyData", "")

        kb = InlineKeyboard().row().row(("Go", "go:1")).row()

        self.assertEqual(
            kb.to_reply_markup(),
            {"inline_keyboard": [[{"text": "Go", "callback_data": "go:1"}]]},
        )

        self.assertIsNone(normalize_reply_markup(None))

        self.assertEqual(
            escape_html('<a href="x">&\'</a>'),
            "&lt;a href=&quot;x&quot;&gt;&amp;&#x27;&lt;/a&gt;",
        )


if __name__ == "__main__":
    unittest.main()
