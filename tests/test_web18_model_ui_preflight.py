"""Privacy and data-shape tests for live ChatGPT model preflight."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest


FILE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_model_ui_preflight.py")
SPEC = importlib.util.spec_from_file_location("web18_model_ui_preflight", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ModelPreflightTest(unittest.TestCase):
    def test_fields_only_allow_counts_bools_and_short_model_labels(self):
        value = {
            "owner_project_page": True,
            "model_control_count": 1, "model_control_label": "GPT 5.1",
            "model_control_aria": "Model picker", "model_testid_recognized": True,
            "editor_count": 1, "editor_blank": True, "existing_messages": 0,
            "visible_thinking_control": False, "visible_instant_control": False,
            "visible_auto_control": False, "visible_effort_aria_control": False,
            "title_challenge": False}
        self.assertEqual(mod.validate(value), value)
        for invalid in ({**value, "model_control_label": "🔑"},
                        {**value, "existing_messages": -1},
                        {**value, "model_control_aria": "x" * 71},
                        {**value, "page_text": "hi"}):
            with self.assertRaises(RuntimeError):
                mod.validate(invalid)

    def test_script_not_navigating_or_sending(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn("owner_project_page", mod.expression())
        for forbidden in ("Input.insertText", "Page.navigate", ".click(",
                          "document.cookie", "Storage.getCookies",
                          "Network.getCookies", "location.href ="):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
