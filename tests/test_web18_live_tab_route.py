"""Private ChatGPT tab routing must be classified without disclosing URLs."""

from __future__ import annotations

import importlib.util
import hashlib
import json
from io import StringIO
from contextlib import redirect_stdout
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

    def test_exact_project_route_with_tracking_and_wrong_prefix(self):
        good = ("https://chatgpt.com/g/" + mod.PROJECT_ID
                + "-ai-agent-engine/project")
        self.assertTrue(mod.target_project_url(good))
        self.assertTrue(mod.target_project_url(good + "?utm_source=chatgpt.com"))
        for bad in (good + "?other=value", good + "#fragment",
                    good + "/nested", "http" + good[5:],
                    good.replace("chatgpt.com", "chatgpt.com.evil")):
            self.assertFalse(mod.target_project_url(bad))

    def test_hashed_chat_match_does_not_store_private_uuid(self):
        chat_id = "12345678-1234-1234-1234-123456789abc"
        private = ("https://chatgpt.com/g/" + mod.PROJECT_ID
                   + "-ai-agent-engine/c/" + chat_id)
        digest = hashlib.sha256(chat_id.encode("ascii")).hexdigest()
        with patch.object(mod, "TARGET_CHAT_ID_SHA256", digest):
            self.assertTrue(mod.target_chat_url(private))
            self.assertFalse(mod.target_chat_url(private + "?query=1"))
            self.assertFalse(mod.target_chat_url(private.replace(
                "ai-agent-engine", "different") + "#hidden"))
            self.assertFalse(mod.target_chat_url(private.replace(
                mod.PROJECT_ID, "g-p-other-project")))
            self.assertFalse(mod.target_chat_url(
                "https://chatgpt.com/share/" + chat_id))
        self.assertNotIn("6b042701-2388", SCRIPT.read_text(encoding="utf-8"))
        self.assertEqual(len(mod.TARGET_CHAT_ID_SHA256), 64)

    def test_existing_multitab_browser_inventory_up_to_32(self):
        class Response:
            status = 200
            def __init__(self, count):
                self.payload = json.dumps([
                    {"type": "page", "url": "https://chatgpt.com/"}
                    for _ in range(count)]).encode()
            def read(self, n):
                return self.payload[:n]
        class Connection:
            def __init__(self, count):
                self.count = count
            def request(self, method, target):
                if (method, target) != ("GET", "/json/list"):
                    raise AssertionError("read-only browser inventory")
            def getresponse(self):
                return Response(self.count)
            def close(self):
                pass
        for count in (9, 32):
            with patch.object(mod.http.client, "HTTPConnection",
                              return_value=Connection(count)):
                self.assertEqual(len(mod.list_pages()), count)
        with patch.object(mod.http.client, "HTTPConnection",
                          return_value=Connection(33)):
            with self.assertRaisesRegex(RuntimeError, "tab count"):
                mod.list_pages()

    def test_only_bounded_flags_exported_with_existing_owner_tabs(self):
        owner = "https://chatgpt.com/g/" + mod.PROJECT_ID + "-ai-agent-engine"
        synthetic = "12345678-1234-1234-1234-123456789abc"
        expected = owner + "/c/" + synthetic
        source = [{"type": "page", "url": "https://chatgpt.com/"}] * 9
        source += [{"type": "page", "url": owner + "/project"},
                   {"type": "page", "url": expected}]
        browser = Mock()
        browser.baseline.return_value = None
        installer = Mock()
        installer.current_browser_healthy.return_value = True
        ui = Mock()
        ui.safe_target.return_value = "ws://127.0.0.1:9222/devtools/page/synthetic"
        ui.probe_ui.return_value = {
            "valid_origin": True, "generic_editor_visible": True,
            "login_button_visible": False, "title_challenge": False,
            "challenge_marker_present": False}
        def module(name):
            return {"web18_persistent_chromium": browser,
                    "web18_install_reboot_autostart": installer,
                    "web18_verify_browser_session": ui}[name]
        digest = hashlib.sha256(synthetic.encode()).hexdigest()
        with (patch.object(mod, "module", side_effect=module),
              patch.object(mod, "list_pages", return_value=source),
              patch.object(mod, "TARGET_CHAT_ID_SHA256", digest),
              patch.object(mod.os, "geteuid", return_value=0),
              patch.dict(mod.os.environ, {"AE_EXPECTED_CURRENT": mod.EXPECTED,
                                          "AE_REQUEST_ID": "a" * 32}),
              redirect_stdout(StringIO()) as output):
            mod.main()
        data = json.loads(output.getvalue().split(" ", 1)[1])
        self.assertTrue(data["exact_project_target_open"])
        self.assertTrue(data["exact_owner_chat_target_open"])
        self.assertTrue(data["exact_project_target_editor_ready"])
        self.assertTrue(data["exact_owner_chat_target_editor_ready"])
        self.assertEqual(data["page_count"], 11)
        self.assertTrue(data["production_unchanged"])
        self.assertFalse(data["raw_urls_exported"])
        self.assertNotIn(synthetic, str(data))
        self.assertNotIn(owner, str(data))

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
