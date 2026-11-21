"""Privacy-preserving route classification of owner Chromium tabs."""

import importlib.util
from pathlib import Path
import unittest


FILE = Path(__file__).resolve().parents[1] / "ops/admin-scripts/web18_browser_tab_inventory.py"
SPEC = importlib.util.spec_from_file_location("web18_browser_tab_inventory", FILE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class InventoryTest(unittest.TestCase):
    def test_exact_project_segment_only(self):
        self.assertEqual(mod.kind("https://chatgpt.com/g/" + mod.PROJECT_ID),
                         "owner_project_path")
        self.assertEqual(mod.kind("https://chatgpt.com/g/" + mod.PROJECT_ID
                                  + "/c/12345678-1234-1234-1234-123456789abc"),
                         "owner_project_path")
        self.assertNotEqual(mod.kind("https://chatgpt.com/g/" + mod.PROJECT_ID
                                     + "-evil"), "owner_project_path")
        self.assertNotEqual(mod.kind("https://chatgpt.com/?project="
                                     + mod.PROJECT_ID), "owner_project_path")

    def test_never_discloses_unknown_foreign_domains(self):
        self.assertEqual(mod.kind("https://example.org/secrets/private"),
                         "other_origin")
        self.assertEqual(mod.kind("https://chatgpt.com.evil.org/g/"
                                  + mod.PROJECT_ID), "other_origin")
        self.assertEqual(mod.kind("chrome-error://chromewebdata/"),
                         "browser_internal")
        self.assertEqual(mod.kind("https://auth.openai.com/authorize"),
                         "openai_login")

    def test_chat_without_project_is_not_claimed_as_project(self):
        self.assertEqual(mod.kind("https://chatgpt.com/c/"
                                  "12345678-1234-1234-1234-123456789abc"),
                         "chat_without_project_path")

    def test_no_cookie_message_or_write_protocol(self):
        source = FILE.read_text(encoding="utf-8")
        self.assertIn('"raw_urls_and_text_not_logged": True', source)
        for forbidden in ("Storage.getCookies", "Network.getCookies", ".click(",
                          ".fill(", "Page.navigate", "Input.insertText"):
            self.assertNotIn(forbidden, source)


if __name__ == "__main__":
    unittest.main()
