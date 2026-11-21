"""Failure-closed recovery for the one disposable WEB-18 browser page."""

from __future__ import annotations

import ast
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_web18_picker_temporary_tab import FakeContext, PROJECT


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_cleanup_disposable_tab.py")
SPEC = importlib.util.spec_from_file_location("web18_cleanup_disposable_tab", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def context_with_temporary(*, original_age=7200000, candidate_age=120000,
                           candidate_draft=True, candidate_route=None):
    context = FakeContext()
    original = context.pages[1]
    original.evaluate = lambda expression: original_age
    candidate = context.new_page()
    candidate.url = candidate_route or "https://chatgpt.com/g/" + PROJECT
    candidate.editor.text_present = candidate_draft
    candidate.evaluate = lambda expression: candidate_age
    return context, candidate


def run_child(context):
    playwright = ModuleType("playwright")
    sync_api = ModuleType("playwright.sync_api")
    browser = SimpleNamespace(contexts=[context])
    client = SimpleNamespace(chromium=SimpleNamespace(
        connect_over_cdp=lambda *args, **kwargs: browser))

    class Runtime:
        def __enter__(self):
            return client

        def __exit__(self, *_):
            return False

    sync_api.sync_playwright = Runtime
    output = StringIO()
    with patch.dict(sys.modules, {"playwright": playwright,
                                  "playwright.sync_api": sync_api}):
        with redirect_stdout(output):
            exec(compile(mod.CHILD_PROBE, "<disposable cleanup>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class CleanupTests(unittest.TestCase):
    def test_closes_only_newest_project_page_preserves_originals(self):
        context, candidate = context_with_temporary()
        originals = context.pages[:2]
        result = run_child(context)
        self.assertTrue(all(result[key] for key in mod.BOOL_FIELDS))
        self.assertEqual(context.pages, originals)
        self.assertTrue(candidate.closed)
        self.assertEqual(result["after_count"], 2)

    def test_closes_correct_page_regardless_of_cdp_page_order(self):
        for order in ((2, 0, 1), (1, 2, 0), (1, 0, 2)):
            with self.subTest(order=order):
                context, candidate = context_with_temporary()
                originals = context.pages[:2]
                context.pages = [context.pages[index] for index in order]
                result = run_child(context)
                self.assertTrue(result["candidate_closed"])
                self.assertTrue(result["two_original_tabs_preserved"])
                self.assertCountEqual(context.pages, originals)
                self.assertTrue(candidate.closed)

    def test_ambiguity_holds_and_does_not_close(self):
        scenarios = (
            {"original_age": 300000},
            {"candidate_age": 2200000},
            {"original_age": 120000},
            {"candidate_draft": False},
            {"candidate_route": "https://chatgpt.com/g/foreign"},
        )
        for kwargs in scenarios:
            with self.subTest(kwargs=kwargs):
                context, candidate = context_with_temporary(**kwargs)
                result = run_child(context)
                self.assertFalse(result["candidate_closed"])
                self.assertFalse(candidate.closed)
                self.assertEqual(len(context.pages), 3)

    def test_no_third_page_holds_without_mutation(self):
        context = FakeContext()
        originals = list(context.pages)
        result = run_child(context)
        self.assertEqual(context.pages, originals)
        self.assertFalse(result["three_tabs"])

    def test_close_signature_is_real_playwright_signature(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count("candidate.close("), 1)
        self.assertIn("candidate.close(run_before_unload=False)", mod.CHILD_PROBE)
        self.assertNotIn("candidate.close(timeout=", mod.CHILD_PROBE)
        for forbidden in (".click(", ".fill(", ".goto(", ".press(",
                          ".select_option(", "original.close(",
                          "document.cookie", "localStorage", "page.content("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_bad_release_prevents_browser_connection(self):
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("wrong release")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "wrong release"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
