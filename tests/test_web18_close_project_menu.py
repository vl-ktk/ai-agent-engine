"""Escape-only recovery from an already open WEB-18 model picker."""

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
    "ops/admin-scripts/web18_close_project_menu.py")
SPEC = importlib.util.spec_from_file_location("web18_close_project_menu", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def pages(*, popup_open=True, project_draft=True, popup_instant=True):
    home = FakePicker(empty=False)
    home.url = "https://chatgpt.com/"
    home.editor.evaluate = lambda _: True
    project = FakePicker(empty=False)
    project.editor.evaluate = lambda _: project_draft
    def evaluate(expression):
        if "roots.length===1" in expression:
            return popup_open and popup_instant and not project.escapes
        return 1 if popup_open and not project.escapes else 0

    project.evaluate = evaluate

    def press(key):
        if key != "Escape":
            raise AssertionError("unreviewed keyboard input")
        project.escapes += 1

    project.keyboard = SimpleNamespace(press=press)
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
            exec(compile(mod.CHILD_PROBE, "<escape cleanup>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class MenuCleanupTests(unittest.TestCase):
    def test_open_project_menu_gets_one_escape_and_no_click(self):
        home, project = pages()
        result = run_child([home, project])
        self.assertTrue(result["escape_sent"])
        self.assertTrue(result["popup_has_instant_option"])
        self.assertTrue(result["project_popup_closed_after"])
        self.assertEqual((project.escapes, project.clicks), (1, 0))
        self.assertTrue(result["project_draft_after"])
        self.assertTrue(result["home_draft_after"])
        self.assertTrue(result["tabs_preserved"])
        self.assertEqual(result["project_popup_after"], 0)

    def test_already_closed_does_not_press_escape(self):
        home, project = pages(popup_open=False)
        result = run_child([project, home])
        self.assertTrue(result["menu_already_closed"])
        self.assertFalse(result["escape_sent"])
        self.assertEqual(project.escapes, 0)

    def test_missing_draft_other_popup_or_extra_page_holds(self):
        home, project = pages(project_draft=False)
        self.assertFalse(run_child([home, project])["escape_sent"])
        home, project = pages(popup_instant=False)
        self.assertFalse(run_child([home, project])["escape_sent"])
        home, project = pages()
        self.assertFalse(run_child([home, project, FakePicker()])["escape_sent"])

    def test_strict_keyboard_api_no_timeout_no_model_click(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count('page.keyboard.press("Escape")'), 1)
        for forbidden in ('.press("Escape",timeout=', ".click(", ".fill(",
                          ".goto(", ".new_page(", ".select_option(",
                          "document.cookie", "localStorage", "screenshot(",
                          "page.content(", "browser.close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_untrusted_result_or_baseline_holds(self):
        import json
        valid = {key: False for key in mod.BOOL_FIELDS}
        valid.update({key: 0 for key in mod.COUNT_FIELDS})
        for bad in ({**valid, "escape_sent": 1},
                    {**valid, "project_popup_before": 100},
                    {**valid, "draft_text": "private"}):
            with self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_CLOSE_MODEL_MENU_CHILD " + json.dumps(bad))
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("wrong production")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "wrong production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
