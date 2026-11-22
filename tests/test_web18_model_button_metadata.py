"""WEB-18 project and home model button inventory has no mutations."""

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

from tests.test_web18_picker_temporary_tab import FakePage, PROJECT


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_model_button_metadata.py")
SPEC = importlib.util.spec_from_file_location("web18_model_button_metadata", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def owner_pages(*, home_draft=True, project_draft=True):
    home = FakePage("https://chatgpt.com/", draft=home_draft)
    project = FakePage("https://chatgpt.com/g/" + PROJECT + "-engine/project",
                       draft=project_draft)
    home.evaluate = lambda _: 0
    project.evaluate = lambda _: 0
    return home, project


def run_child(pages):
    playwright = ModuleType("playwright")
    sync_api = ModuleType("playwright.sync_api")
    context = SimpleNamespace(pages=list(pages))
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
            exec(compile(mod.CHILD_PROBE, "<model metadata>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class ButtonMetadataTests(unittest.TestCase):
    def test_two_verified_buttons_no_click_no_text_export(self):
        home, project = owner_pages()
        result = run_child([home, project])
        self.assertTrue(all(result[key] for key in mod.BOOL_FIELDS))
        self.assertEqual((result["before_count"], result["after_count"]), (2, 2))
        self.assertEqual((result["home_button_count"],
                          result["project_button_count"]), (1, 1))
        self.assertEqual((home.trigger.clicks, project.trigger.clicks), (0, 0))

    def test_order_independent(self):
        home, project = owner_pages()
        result = run_child([project, home])
        self.assertTrue(result["exact_original_tabs"])
        self.assertTrue(result["urls_preserved"])

    def test_ambiguous_or_other_project_holds(self):
        home, project = owner_pages()
        result = run_child([home, project, FakePage("about:blank")])
        self.assertFalse(result["exact_original_tabs"])
        foreign = FakePage("https://chatgpt.com/g/foreign", draft=True)
        self.assertFalse(run_child([home, foreign])["exact_original_tabs"])
        self.assertEqual((home.trigger.clicks, project.trigger.clicks), (0, 0))

    def test_button_ui_drift_is_bounded(self):
        home, project = owner_pages()
        home.trigger.selected = "Unreviewed model"
        project.trigger.count = lambda: 0
        result = run_child([home, project])
        self.assertFalse(result["home_instant_label"])
        self.assertEqual(result["project_button_count"], 0)
        self.assertFalse(result["project_button_visible"])

    def test_probe_never_interacts_or_exports_private_strings(self):
        ast.parse(mod.CHILD_PROBE)
        for forbidden in (".click(", ".fill(", ".goto(", ".press(",
                          "context.new_page(", ".close(", ".select_option(",
                          "document.cookie", "localStorage", "page.content(",
                          "screenshot("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)
        self.assertIn('button[aria-label="Select ChatGPT model"]', mod.CHILD_PROBE)
        self.assertIn("Instant", mod.CHILD_PROBE)

    def test_parser_holds_unexpected_values_and_baseline(self):
        import json
        valid = {key: False for key in mod.BOOL_FIELDS}
        valid.update({key: 0 for key in mod.COUNT_FIELDS})
        for result in ({**valid, "home_instant_label": "private"},
                       {**valid, "project_button_count": 100},
                       {**valid, "draft_text": "secret"}):
            with self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_MODEL_BUTTON_CHILD " + json.dumps(result))
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("changed production")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "changed production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
