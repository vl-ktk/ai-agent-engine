"""Private ChatGPT tab routing must be classified without disclosing URLs."""

from __future__ import annotations

import importlib.util
from pathlib import Path
import unittest
from unittest.mock import Mock, patch


SCRIPT = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_live_tab_route.py")
SPEC = importlib.util.spec_from_file_location("web18_live_tab_route", SCRIPT)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class RouteClassificationTests(unittest.TestCase):
    def test_home_project_chat_and_slug_are_distinct(self):
        base = "https://chatgpt.com/g/" + mod.PROJECT_ID
        chat = "/c/12345678-1234-1234-1234-123456789abc"
        samples = {
            "https://chatgpt.com/": "chatgpt_home",
            base: "owner_project_other",
            base + "/project": "owner_project_other",
            base + "-ai-agent-engine/project": "owner_project_other",
            base + chat: "owner_project_conversation",
            base + "-ai-agent-engine" + chat: "owner_project_conversation",
            "https://chatgpt.com/c/12345678-1234-1234-1234-123456789abc": "other_conversation",
            "https://auth.openai.com/authorize": "openai_auth",
            "chrome://newtab/": "browser_internal",
            "https://example.com/": "other_origin",
        }
        for url, expected in samples.items():
            with self.subTest(expected=expected):
                self.assertEqual(mod.classify(url)["route_kind"], expected)
        result = mod.classify(base + "-ai-agent-engine" + chat + "?tmp=secret#state")
        self.assertEqual(result["route_kind"], "owner_project_conversation")
        self.assertTrue(result["has_query"])
        self.assertTrue(result["has_fragment"])
        self.assertNotIn("secret", str(result))

    def test_only_safe_flags_leave_the_classifier(self):
        for candidate in ("", "x" * 5000, "http://chatgpt.com/", "https://chatgpt.com.evil/",
                          "https://foo:secret@chatgpt.com/", "http://127.0.0.1:9222"):
            with self.subTest(candidate=candidate[:20]):
                flags = mod.classify(candidate)
                self.assertEqual(set(flags), {"route_kind", "owner_project_slug",
                                              "chat_id_suffix", "has_query", "has_fragment"})
                self.assertFalse(flags["owner_project_slug"])
                self.assertNotIn("secret", str(flags))

    def test_probe_never_changes_browser_or_reads_page(self):
        source = SCRIPT.read_text(encoding="utf-8")
        self.assertIn('connection.request("GET", "/json/list")', source)
        self.assertIn("browser.baseline()", source)
        self.assertIn("installer.current_browser_healthy()", source)
        self.assertIn('"raw_urls_exported": False', source)
        for forbidden in ('"/json/new"', '"PUT"', "page.goto", "new_page",
                          "page.evaluate", "cookies(", "browser.close",
                          "systemctl restart", '"browser_send": True'):
            self.assertNotIn(forbidden, source)

    def test_wrong_release_prevents_reading_live_tab(self):
        browser = Mock()
        browser.baseline.side_effect = RuntimeError("baseline changed; HOLD")
        with patch.object(mod, "module", return_value=browser), \
                patch.object(mod, "list_pages") as list_pages:
            with self.assertRaisesRegex(RuntimeError, "HOLD"):
                mod.main()
            list_pages.assert_not_called()


if __name__ == "__main__":
    unittest.main()
