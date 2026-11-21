"""Offline safety tests for owner ChatGPT sidebar link identity proof."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest import mock


FILE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_identify_project_tab.py")
SPEC = importlib.util.spec_from_file_location("web18_identify_project_tab", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class ProjectTabIdentityTest(unittest.TestCase):
    def test_validate_strict_privacy_shape(self):
        fields = {
            "trusted_origin", "sidebar_owner_link_found",
            "sidebar_owner_link_project_suffix", "current_tab_owner_prefix",
            "current_tab_link_path_exact", "current_tab_link_path_child",
            "current_tab_is_home", "current_tab_project_suffix",
            "current_tab_has_slug", "visible_editor", "title_challenge"}
        payload = {key: False for key in fields}
        payload["sidebar_owner_link_count"] = 1
        self.assertEqual(mod.validate(payload), payload)
        for invalid in ({**payload, "extra": "secret"},
                        {**payload, "current_tab_owner_prefix": "yes"},
                        {**payload, "sidebar_owner_link_count": 100}):
            with self.assertRaises(RuntimeError):
                mod.validate(invalid)

    def test_fixed_selector_query_no_text_or_writes(self):
        source = FILE.read_text(encoding="utf-8")
        script = mod.expression()
        self.assertIn(mod.PROJECT_ID, script)
        self.assertIn("new URL(a.href)", script)
        self.assertIn("current_tab_owner_prefix", script)
        self.assertIn("sidebar_owner_link_count", script)
        for forbidden in ("innerText", "textContent", "document.cookie",
                          "Network.getCookies", "Page.navigate", ".click(",
                          "location.href =", "Input.dispatchKeyEvent"):
            self.assertNotIn(forbidden, source)

    def test_guard_runs_before_live_inspection(self):
        with mock.patch.object(mod.runpy, "run_path",
                               return_value={"baseline": mock.Mock(
                                   side_effect=RuntimeError("guarded"))}) as run:
            with self.assertRaisesRegex(RuntimeError, "guarded"):
                mod.main()
            run.assert_called_once()


if __name__ == "__main__":
    unittest.main()
