"""Only existing project-tab selectors may be observed by the WEB-18 adapter."""

from __future__ import annotations

import ast
import importlib.util
import json
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_project_adapter_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_project_adapter_readonly", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ProjectAdapterReadOnlyTests(unittest.TestCase):
    def test_constrained_child_uses_real_adapter_without_page_opener(self):
        child = mod.CHILD_PROBE
        ast.parse(child)
        self.assertIn("CDPBrowserPort(profile,cfg,open_page=never_open)", child)
        self.assertIn("adapter._composer(page)", child)
        self.assertIn("raise RuntimeError(\"read-only adapter gate", child)
        self.assertIn("browser.contexts[0].pages", child)
        self.assertIn("len(targets)==1", child)
        self.assertIn("out[\"home_tab_count\"]==1", child)
        for forbidden in ("new_page", ".goto(", ".fill(", ".click(",
                          ".type(", ".press(", ".evaluate(", ".inner_text(",
                          "page.content", "page.close", "browser.close",
                          "storage_state(", "cookies(", "_assert_page(",
                          "_complete_once(", ".complete(", "page.screenshot("):
            self.assertNotIn(forbidden, child)

    def test_accepts_only_private_boolean_and_bounded_counts(self):
        values = {"one_context": True, "page_count": 2,
                  "project_tab_count": 1, "home_tab_count": 1,
                  "adapter_constructed": True, "adapter_editor_found": True,
                  "editor_role_count": 1, "model_control_count": 1}
        self.assertEqual(mod.parse_result("WEB18_CHILD " + json.dumps(values) + "\n"),
                         values)
        for invalid in (
            "other " + json.dumps(values),
            "WEB18_CHILD " + json.dumps({**values, "model_control_count": 100}),
            "WEB18_CHILD " + json.dumps({**values, "raw_page_text": "private"}),
            "WEB18_CHILD " + json.dumps({**values, "one_context": 1}),
        ):
            with self.assertRaises(RuntimeError):
                mod.parse_result(invalid)

    def test_release_pinned_and_no_live_browser_mutation(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn('"-u", "ae-runtime"', source)
        self.assertIn('"model_and_effort_verified": False', source)
        self.assertIn('"conversation_pin_verified": False', source)
        self.assertIn('"browser_send": False', source)
        for forbidden in ("os.rename(", "os.replace(", "promote_release(",
                          '"systemctl", "restart"', '"pip", "install"',
                          "open_exact_tab(", '"PUT", "/json/new"'):
            self.assertNotIn(forbidden, source)

    def test_wrong_production_prevents_any_cdp_probe(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("wrong current; HOLD")
        with patch.object(mod, "module", return_value=browser), \
                patch.object(mod.subprocess, "run") as run:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.main()
            run.assert_not_called()


if __name__ == "__main__":
    unittest.main()
