"""The home-only WEB-18 picker never touches a protected project draft."""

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

from tests.test_web18_picker_menu_readonly import FakePicker


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_home_picker_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_home_picker_readonly", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def pages(*, home_empty=True, project_draft=True, popup="menu"):
    home = FakePicker(haspopup=popup, empty=home_empty)
    home.url = "https://chatgpt.com/"
    project = FakePicker(empty=False)
    project.editor.evaluate = lambda _: project_draft
    return home, project


def run_child(existing):
    playwright = ModuleType("playwright")
    sync_api = ModuleType("playwright.sync_api")
    context = SimpleNamespace(pages=list(existing))
    client = SimpleNamespace(chromium=SimpleNamespace(
        connect_over_cdp=lambda *args, **kwargs:
        SimpleNamespace(contexts=[context])))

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
            exec(compile(mod.CHILD_PROBE, "<home picker>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class HomePickerTests(unittest.TestCase):
    def test_home_picker_click_once_and_escape_original_draft_untouched(self):
        home, project = pages()
        result = run_child([home, project])
        self.assertTrue(all(result[key] for key in mod.BOOL_FIELDS))
        self.assertEqual((home.clicks, home.escapes), (1, 1))
        self.assertEqual((project.clicks, project.escapes), (0, 0))
        self.assertEqual(result["modes"], ["Instant", "Medium", "High"])
        self.assertEqual((result["before_count"], result["after_count"]), (2, 2))

    def test_page_order_has_no_effect(self):
        home, project = pages()
        result = run_child([project, home])
        self.assertTrue(result["trigger_clicked"])
        self.assertTrue(result["original_urls_preserved"])
        self.assertEqual((project.clicks, home.clicks), (0, 1))

    def test_home_draft_project_missing_draft_or_wrong_trigger_holds(self):
        scenarios = (
            {"home_empty": False},
            {"project_draft": False},
            {"popup": None},
        )
        for kwargs in scenarios:
            with self.subTest(kwargs=kwargs):
                home, project = pages(**kwargs)
                result = run_child([home, project])
                self.assertFalse(result["trigger_clicked"])
                self.assertEqual((home.clicks, project.clicks), (0, 0))

    def test_extra_page_holds_without_click(self):
        home, project = pages()
        extra = FakePicker()
        result = run_child([home, project, extra])
        self.assertFalse(result["exact_original_tabs"])
        self.assertEqual((home.clicks, project.clicks, extra.clicks), (0, 0, 0))

    def test_only_home_trigger_and_escape_are_allowed(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count("trigger.click("), 1)
        self.assertEqual(mod.CHILD_PROBE.count('home.keyboard.press("Escape"'), 1)
        for forbidden in ("original.click(", "project.click(", "page.goto(",
                          "context.new_page(", ".fill(", ".select_option(",
                          "send.click(", "document.cookie", "localStorage",
                          "screenshot(", "browser.close(", "context.close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_untrusted_result_and_changed_release_hold(self):
        import json
        valid = {key: False for key in mod.BOOL_FIELDS}
        valid.update({key: 0 for key in mod.COUNT_FIELDS})
        valid["modes"] = []
        for bad in ({**valid, "modes": ["SECRET"]},
                    {**valid, "modes": ["High", "Instant"]},
                    {**valid, "project_draft_before": "private"},
                    {**valid, "before_count": 100},
                    {**valid, "raw_chat": "secret"}):
            with self.subTest(bad=bad), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_HOME_PICKER_CHILD " + json.dumps(bad))
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("unexpected production")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "unexpected production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
