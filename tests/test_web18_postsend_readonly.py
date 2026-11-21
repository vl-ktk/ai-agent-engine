"""Safe message-shape and project path tests for WEB-18 unknown send."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


FILE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_postsend_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_postsend_readonly", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class PostSendReadOnlyTest(unittest.TestCase):
    def test_only_one_owner_project_chat_route(self):
        good = "https://chatgpt.com/g/" + mod.PROJECT_ID + (
            "-ai-agent-engine/c/12345678-1234-1234-1234-123456789abc")
        self.assertTrue(mod.conversation_path(good))
        for bad in ("https://evil.example/g/" + mod.PROJECT_ID +
                    "-ai-agent-engine/c/12345678-1234-1234-1234-123456789abc",
                    "https://chatgpt.com/", "https://chatgpt.com/g/" +
                    mod.PROJECT_ID + "-ai-agent-engine/project"):
            self.assertFalse(mod.conversation_path(bad))

    def test_privacy_bounded_dom_result(self):
        booleans = {"origin_valid", "route_is_conversation", "main_present",
                    "main_visible", "test_prompt_visible", "app_root",
                    "challenge_visible", "error_alert", "document_ready"}
        counts = {"main_chars", "marker_occurrences", "role_message_count",
                  "testid_turn_count", "message_id_count", "article_count",
                  "editor_count", "ack_text_nodes", "prompt_text_nodes",
                  "standalone_ack_text_nodes", "editor_ack_text_nodes"}
        data = {k: True for k in booleans}
        data.update({k: 1 for k in counts})
        data.update({"prompt_ancestors": [{"tag": "DIV", "role": "", "testid": "",
                                           "classes": ["text-base"]}],
                     "reply_ancestors": [{"tag": "P", "role": "", "testid": "",
                                          "classes": []}]})
        self.assertEqual(mod.validate(data), data)
        with self.assertRaises(RuntimeError):
            mod.validate({**data, "message_body": "private"})
        with self.assertRaises(RuntimeError):
            mod.validate({**data, "reply_ancestors": [
                {"tag": "DIV", "role": "", "testid": "private text!", "classes": []}]})

    def test_never_clicks_or_navigates(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn("marker_occurrences", mod.expression())
        for forbidden in (".click(", "Input.insertText", "Page.navigate",
                          "Network.getCookies", "document.cookie"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
