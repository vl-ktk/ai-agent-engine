"""WEB-18 must inspect the real existing tab without a browser mutation."""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_live_adapter_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_live_adapter_readonly", SCRIPT)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ReadOnlyAdapterTests(unittest.TestCase):
    def test_parses_only_bounded_metadata(self):
        original = {"one_context": True, "owner_conversation_count": 1,
                    "adapter_constructed": True, "editor_found": True,
                    "assistant_turn_count": 2, "page_count": 3}
        self.assertEqual(mod.parse_result("WEB18_CHILD " + json.dumps(original) + "\n"), original)
        for invalid in (
            "HEADER " + json.dumps(original),
            "WEB18_CHILD " + json.dumps({**original, "raw_url": "https://chatgpt.com/"}),
            "WEB18_CHILD " + json.dumps({**original, "assistant_turn_count": "2"}),
            "WEB18_CHILD " + json.dumps({**original, "page_count": 100}),
            "WEB18_CHILD " + json.dumps(original) + "\nprivate\n",
        ):
            with self.assertRaises(RuntimeError):
                mod.parse_result(invalid)

    def test_actual_adapter_constructor_and_composer_only(self):
        source = mod.CHILD_PROBE
        ast.parse(source)
        self.assertIn("CDPBrowserConfig", source)
        self.assertIn("CDPBrowserPort(profile,cfg)", source)
        self.assertIn("adapter._composer(page)", source)
        self.assertIn("browser.contexts[0].pages", source)
        self.assertIn("owned(page.url)", source)
        self.assertIn("len(targets)==1", source)
        self.assertIn("connect_over_cdp", source)
        for forbidden in ("new_page", ".goto(", ".fill(", ".click(",
                          ".type(", ".press(", ".evaluate(", ".inner_text(",
                          "page.content", "page.close", "browser.close",
                          "document.cookie", "storage_state", "screenshot(",
                          "_assert_page(", "_complete_once(", ".complete("):
            self.assertNotIn(forbidden, source)

    def test_source_pins_exact_existing_runtime_and_active_baseline(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn('"-u", "ae-runtime"', source)
        self.assertIn('"browser_send": False', source)
        self.assertIn('"conversation_text_read": False', source)
        self.assertIn('"model_effort_labels_verified": False', source)
        for forbidden in ("os.replace(", "os.rename(", "promote_release(",
                          '"systemctl", "restart"', '"pip", "install"',
                          '"send", "click"', "browser.launch("):
            self.assertNotIn(forbidden, source)

    def test_does_not_start_without_correct_live_controller(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("release changed; HOLD")
        with patch.object(mod, "module", return_value=browser), \
                patch.object(mod.subprocess, "run") as command:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.main()
            command.assert_not_called()


if __name__ == "__main__":
    unittest.main()
