"""Offline guard tests for the one-and-only WEB-18 ChatGPT live attempt."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_once_live_smoke.py")
SPEC = importlib.util.spec_from_file_location("web18_once_live_smoke", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class OneLiveSmokeTest(unittest.TestCase):
    def test_exact_scope_and_only_one_click(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn(mod.PROJECT_ID, source)
        self.assertIn("'Instant'", mod.common_js())
        self.assertIn("path.endsWith('/project')", mod.common_js())
        self.assertIn("emptyChat", mod.common_js())
        self.assertIn(mod.PROMPT, mod.send_once_js())
        self.assertIn(mod.PROMPT, mod.ready_to_send_js())
        self.assertIn('button[aria-label*="Send"]', mod.SEND)
        self.assertIn('button[aria-label*="Отправ"]', mod.SEND)
        self.assertEqual(source.count("send[0].click()"), 1)
        self.assertNotIn("page.reload(", source)
        self.assertNotIn("Network.getCookies", source)
        self.assertNotIn("Storage.getCookies", source)
        self.assertNotIn("document.cookie", source)

    def test_no_unknown_operations_or_arbitrary_insert(self):
        funcs = {}
        with self.assertRaisesRegex(RuntimeError, "unapproved CDP operation"):
            mod.cdpcall("ws://127.0.0.1:9222/devtools/page/12345678",
                        "Network.getCookies", {}, funcs)
        with self.assertRaisesRegex(RuntimeError, "unapproved browser input"):
            mod.cdpcall("ws://127.0.0.1:9222/devtools/page/12345678",
                        "Input.insertText", {"text": "wrong"}, funcs)
        with self.assertRaisesRegex(RuntimeError, "untrusted CDP target"):
            mod.cdpcall("ws://evil.example/devtools/page/12345678",
                        "Input.insertText", {"text": mod.PROMPT}, funcs)

    def test_reply_payload_has_only_privacy_bounded_boolean_counts(self):
        observed = {"owned": True, "assistant_count": 1, "user_count": 1,
                    "ack_matched": True, "generating": False,
                    "conversation_route": True}
        self.assertEqual(mod.validate_outcome(observed), observed)
        for invalid in ({**observed, "assistant_text": "secret"},
                        {**observed, "user_count": -1},
                        {**observed, "ack_matched": "true"}):
            with self.assertRaises(RuntimeError):
                mod.validate_outcome(invalid)

    def test_wrong_tab_blocks_any_send(self):
        nav = {"baseline": mock.Mock(), "helpers": mock.Mock(return_value={
            "local_pages": mock.Mock(return_value=[]),
        })}
        with (mock.patch.object(mod.runpy, "run_path", return_value=nav),
              mock.patch.object(mod, "cdpcall") as call,
              mock.patch.object(mod, "result") as output):
            mod.main()
        call.assert_not_called()
        output.assert_called_once_with("HOLD_WRONG_PROJECT_OR_TAB_COUNT",
                                       sent=False)

    def test_no_resend_on_unknown_click_result(self):
        tab = {"url": "https://chatgpt.com/g/" + mod.PROJECT_ID +
               "-ai-agent-engine/project"}
        funcs = {"local_pages": lambda: [tab],
                 "safe_target": lambda p: "ws://127.0.0.1:9222/devtools/page/12345678"}
        nav = {"baseline": mock.Mock(), "helpers": lambda: funcs}
        calls = []

        def evaluate(_, __, expression):
            calls.append(expression)
            if len(calls) == 1 or len(calls) == 2:
                return True
            raise RuntimeError("lost websocket reply after click")

        with (mock.patch.object(mod.runpy, "run_path", return_value=nav),
              mock.patch.object(mod, "cdpcall", return_value=True) as input_call,
              mock.patch.object(mod, "evaluate", side_effect=evaluate),
              mock.patch.object(mod, "result") as output):
            mod.main()
        self.assertEqual(len(calls), 3)
        input_call.assert_called_once()
        output.assert_called_once_with("HOLD_UNKNOWN_SEND", sent=True)


if __name__ == "__main__":
    unittest.main()
