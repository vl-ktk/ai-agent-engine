"""WEB-18 new project tab is conditional on strict read-only UI preflight."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_open_owner_project_safely.py")
SPEC = importlib.util.spec_from_file_location("web18_open_owner_project_safely", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class SafeOwnerProjectTabTests(unittest.TestCase):
    def setUp(self):
        self.ui = {"valid_origin": True, "home_route": True,
                   "app_root_present": True, "main_present": True,
                   "generic_editor_visible": True,
                   "current_engine_project_link": True,
                   "title_challenge": False, "challenge_marker_present": False,
                   "login_button_visible": False}
        self.route = {"route_kind": "chatgpt_home"}

    def test_all_home_login_evidence_required(self):
        self.assertTrue(mod.authorize_ui(self.ui, self.route))
        for name in self.ui:
            altered = dict(self.ui)
            altered[name] = not altered[name]
            with self.subTest(name=name):
                self.assertFalse(mod.authorize_ui(altered, self.route))
        self.assertFalse(mod.authorize_ui(self.ui, {"route_kind": "owner_project_other"}))

    def test_requires_owner_production_health_before_inspection(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("changed baseline; HOLD")
        with patch.object(mod, "module", return_value=browser):
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.main()

    def test_only_fixed_project_url_on_new_tab_and_never_send(self):
        source = SOURCE.read_text(encoding="utf-8")
        self.assertIn("navigation.open_exact_tab()", source)
        self.assertIn("helpers.probe_ui(original)", source)
        self.assertIn("helpers.probe_ui(ws)", source)
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn('"browser_send": False', source)
        self.assertIn('"credentials_or_conversation_read": False', source)
        for forbidden in (".fill(", ".click(", "send_button.click",
                          "page.goto", "page.evaluate", "browser.close(",
                          '"systemctl", "restart"', "cookies(", "storage_state(",
                          "promote_release(", "os.replace(", "DELETE /json"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
