"""WEB-18: private sidebar metadata stays read-only and non-identifying."""

from contextlib import redirect_stdout
import importlib.util
import io
import json
from pathlib import Path
import sys
import types
import unittest
from unittest.mock import patch


SOURCE = (Path(__file__).resolve().parents[1] /
          "ops/admin-scripts/web18_sidebar_pin_candidates.py")
spec = importlib.util.spec_from_file_location("web18_sidebar_pin_candidates", SOURCE)
assert spec and spec.loader
mod = importlib.util.module_from_spec(spec)
spec.loader.exec_module(mod)

PROJECT = mod.PROJECT_ID
UUID1 = "12345678-1234-1234-1234-123456789abc"
UUID2 = "12345678-1234-1234-1234-123456789abd"
CHAT1 = "https://chatgpt.com/g/" + PROJECT + "-ai-agent-engine/c/" + UUID1
CHAT2 = "https://chatgpt.com/g/" + PROJECT + "-ai-agent-engine/c/" + UUID2


class Locator:
    def __init__(self, *, text="draft", anchors=None):
        self.text = text
        self.anchors = anchors

    def count(self):
        return len(self.anchors) if self.anchors is not None else 1

    def is_visible(self):
        return True

    def evaluate(self, code):
        if "childElementCount" in code:
            return [len(self.text), 1]
        if "trim()" in code:
            return bool(self.text.strip())
        raise AssertionError("unexpected DOM evaluation")

    def evaluate_all(self, code):
        if "getAttribute('href')" not in code or "Exact Token Reply" not in code:
            raise AssertionError("unexpected DOM read")
        results = []
        for entry in self.anchors:
            href, label = entry if isinstance(entry, tuple) else (entry, "")
            results.append({"href": href, "hint": label == "Exact Token Reply"})
        return results


class Page:
    def __init__(self, url, hrefs=()):
        self.url = url
        self.editor = Locator()
        self.anchors = Locator(anchors=list(hrefs))

    def locator(self, selector):
        if selector == '[contenteditable="true"][role="textbox"]':
            return self.editor
        if selector == 'a[href]':
            return self.anchors
        raise AssertionError("unreviewed browser selector")


def run_fake(hrefs, *, draft=True):
    project = Page("https://chatgpt.com/g/" + PROJECT + "-ai-agent-engine", hrefs)
    home = Page("https://chatgpt.com/")
    if not draft:
        project.editor.text = ""
    context = types.SimpleNamespace(pages=[home, project])
    browser = types.SimpleNamespace(contexts=[context])

    class Playwright:
        def __enter__(self):
            self.chromium = types.SimpleNamespace(
                connect_over_cdp=lambda endpoint, timeout: browser)
            return self

        def __exit__(self, *_args):
            return False

    package = types.ModuleType("playwright")
    sync = types.ModuleType("playwright.sync_api")
    sync.sync_playwright = Playwright
    printed = io.StringIO()
    with patch.dict(sys.modules, {"playwright": package,
                                  "playwright.sync_api": sync}):
        with redirect_stdout(printed):
            exec(mod.CHILD_PROBE, {"__name__": "__web18_readonly_probe__"})
    record = mod.parse_child(printed.getvalue())
    return record, home, project


class SidebarCandidateTests(unittest.TestCase):
    def test_only_exact_owner_project_chat_qualifies(self):
        scoped, unscoped, fingerprint = mod.candidate_summary([
            CHAT1, "/g/" + PROJECT + "-ai-agent-engine/c/" + UUID1,
            "https://chatgpt.com/c/" + UUID2,
            "https://chatgpt.com/g/g-p-foreign-123456789/c/" + UUID2,
            "https://evil.example/g/" + PROJECT + "/c/" + UUID2,
            CHAT2 + "?payload=1", CHAT2 + "#fragment",
            "//evil.example/g/" + PROJECT + "/c/" + UUID2,
            "javascript:alert(1)",
        ])
        self.assertEqual((scoped, unscoped), (1, 1))
        self.assertRegex(fingerprint, r"^[0-9a-f]{64}$")
        self.assertNotIn(UUID1, fingerprint)

    def test_multiple_distinct_candidates_never_produce_pin(self):
        scoped, unscoped, fingerprint = mod.candidate_summary([CHAT1, CHAT2])
        self.assertEqual((scoped, unscoped, fingerprint), (2, 0, ""))

    def test_title_hint_requires_exact_whitelist_and_scoped_route(self):
        matches, fingerprint = mod.title_hint_summary([
            {"href": CHAT1, "hint": True},
            {"href": CHAT1, "hint": True},
            {"href": CHAT2, "hint": False},
            {"href": "https://chatgpt.com/c/" + UUID2, "hint": True},
        ])
        self.assertEqual(matches, 1)
        self.assertRegex(fingerprint, r"^[0-9a-f]{64}$")
        self.assertEqual(mod.title_hint_summary([
            {"href": CHAT1, "hint": True},
            {"href": CHAT2, "hint": True},
        ]), (2, ""))
        for wrong in ({"href": CHAT1, "hint": "Exact Token Reply"},
                      {"href": CHAT1, "hint": True, "title": "private"}):
            with self.assertRaises(ValueError):
                mod.title_hint_summary([wrong])

    def test_unbounded_candidates_rejected(self):
        with self.assertRaises(ValueError):
            mod.candidate_summary([CHAT1] * 257)

    def test_child_uses_only_metadata_and_preserves_pages(self):
        record, home, project = run_fake([CHAT1, CHAT1])
        self.assertTrue(record["one_context"])
        self.assertTrue(record["exact_original_tabs"])
        self.assertTrue(record["links_inspected"])
        self.assertTrue(record["drafts_before"])
        self.assertTrue(record["drafts_after"])
        self.assertTrue(record["editor_shapes_preserved"])
        self.assertTrue(record["tabs_preserved"])
        self.assertTrue(record["urls_preserved"])
        self.assertEqual(record["scoped_candidates"], 1)
        self.assertEqual(home.editor.text, "draft")
        self.assertEqual(project.editor.text, "draft")

    def test_child_ambiguous_or_draftless_never_exposes_candidate(self):
        ambiguous, _, _ = run_fake([CHAT1, CHAT2])
        self.assertEqual(ambiguous["scoped_candidates"], 2)
        self.assertEqual(ambiguous["unique_candidate_sha256"], "")
        draftless, _, _ = run_fake([CHAT1], draft=False)
        self.assertFalse(draftless["links_inspected"])
        self.assertEqual(draftless["scoped_candidates"], 0)
        self.assertEqual(draftless["unique_candidate_sha256"], "")

    def test_child_exact_title_only_marks_unverified_candidate(self):
        record, _, _ = run_fake([
            (CHAT1, "Some other chat"),
            (CHAT2, "Exact Token Reply"),
        ])
        self.assertEqual(record["scoped_candidates"], 2)
        self.assertEqual(record["title_hint_matches"], 1)
        self.assertEqual(record["unique_candidate_sha256"], "")
        self.assertRegex(record["title_hint_candidate_sha256"], r"^[0-9a-f]{64}$")
        no_title, _, _ = run_fake([(CHAT1, "Close but not Exact Token Reply")])
        self.assertEqual(no_title["title_hint_matches"], 0)
        self.assertEqual(no_title["title_hint_candidate_sha256"], "")

    def test_parser_rejects_raw_private_url_and_forged_fields(self):
        record, _, _ = run_fake([CHAT1])
        for altered in (
            {**record, "private_url": CHAT1},
            {**record, "unique_candidate_sha256": CHAT1},
            {**record, "scoped_candidates": 2},
            {**record, "tabs_preserved": 1},
            {**record, "title_hint_matches": 1},
            {**record, "title_hint_candidate_sha256": CHAT1},
        ):
            with self.subTest(altered=altered):
                with self.assertRaises(RuntimeError):
                    mod.parse_child("WEB18_SIDEBAR_PIN_CHILD " +
                                    json.dumps(altered))


if __name__ == "__main__":
    unittest.main()
