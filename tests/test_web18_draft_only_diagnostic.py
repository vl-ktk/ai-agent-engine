"""Offline safety tests for the no-send project draft inspection."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


FILE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_draft_only_diagnostic.py")
SPEC = importlib.util.spec_from_file_location("web18_draft_only_diagnostic", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class DraftOnlyDiagnosticTest(unittest.TestCase):
    def test_only_bounded_state_observed(self):
        value = {
            "editor_count": 1, "editor_text_matches": True,
            "editor_content_matches": True, "editor_text_length": 120,
            "editor_focused": True, "editor_inside_form": True,
            "send_testid_count": 1, "send_aria_count": 0,
            "composer_button_count": 1, "recognized_send_count": 0,
            "send_testid_enabled": True, "send_aria_enabled": False,
            "recognized_send_enabled": False, "visible_form_count": 1}
        self.assertEqual(mod.validate(value), value)
        for invalid in ({**value, "page_text": "secret"},
                        {**value, "editor_text_length": 1000},
                        {**value, "editor_focused": "yes"}):
            with self.assertRaises(RuntimeError):
                mod.validate(invalid)

    def test_no_click_or_arbitrary_text_return(self):
        source = FILE.read_text(encoding="utf-8")
        expr = mod.probe_js("test")
        self.assertIn("send_testid_enabled", expr)
        self.assertIn("editor_text_matches", expr)
        for forbidden in (".click(", "send_once_js", "document.cookie",
                          "Network.getCookies", "Page.navigate", "response_text"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
