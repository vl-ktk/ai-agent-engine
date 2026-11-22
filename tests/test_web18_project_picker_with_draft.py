"""One model-picker click must preserve the original project draft."""

from __future__ import annotations

import ast
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch

from tests.test_web18_picker_menu_readonly import FakePicker


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_project_picker_with_draft.py")
SPEC = importlib.util.spec_from_file_location("web18_project_picker_with_draft", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def pages(*, home_draft=True, project_draft=True, home_instant=False,
          project_haspopup="menu", shape_changes=False):
    home = FakePicker(empty=False)
    home.url = "https://chatgpt.com/"
    home.trigger.inner_text = lambda **kwargs: (
        "Instant" if home_instant else "GPT-6")
    project = FakePicker(empty=False, haspopup=project_haspopup)

    def home_editor(expression):
        return home_draft

    calls = [0]

    def project_editor(expression):
        if "childElementCount" in expression:
            calls[0] += 1
            return [18 + (1 if shape_changes and calls[0] > 1 else 0), 1]
        return project_draft

    home.editor.evaluate = home_editor
    project.editor.evaluate = project_editor
    original_evaluate = project.evaluate

    def menu_evaluate(expression):
        if "item_hints" in expression:
            return {"popup_count": 1, "item_count": 3, "slider_count": 1,
                    "modes": ["Instant", "Medium", "High"],
                    "item_hints": [
                        {"hints": ["Instant"], "role": "menuitemradio",
                         "checked": True, "submenu": False,
                         "has_slider": False, "has_text": True,
                         "disabled": False},
                        {"hints": ["Medium"], "role": "menuitemradio",
                         "checked": False, "submenu": False,
                         "has_slider": True, "has_text": True,
                         "disabled": False},
                        {"hints": ["High"], "role": "menuitemradio",
                         "checked": False, "submenu": False,
                         "has_slider": False, "has_text": True,
                         "disabled": False}],
                    "sliders": [{"role": "slider", "effort_hints": ["Medium"],
                                 "nearby_hints": ["Instant", "Medium", "High"],
                                 "numeric_value_present": True,
                                 "value_source": "aria", "numeric_min": 0,
                                 "numeric_now": 0, "numeric_max": 2,
                                 "horizontal": True}]}
        return original_evaluate(expression)

    project.evaluate = menu_evaluate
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
            exec(compile(mod.CHILD_PROBE, "<project picker with draft>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class ProjectPickerWithDraftTests(unittest.TestCase):
    def test_once_open_menu_escape_preserve_both_drafts(self):
        home, project = pages()
        result = run_child([home, project])
        self.assertTrue(all(result[key] for key in mod.BOOL_FIELDS))
        self.assertEqual((project.clicks, project.escapes), (1, 1))
        self.assertEqual((home.clicks, home.escapes), (0, 0))
        self.assertEqual(result["modes"], ["Instant", "Medium", "High"])
        self.assertEqual([item["hints"] for item in result["item_hints"]],
                         [["Instant"], ["Medium"], ["High"]])
        self.assertEqual(result["slider_count"], 1)
        self.assertEqual(result["sliders"][0]["effort_hints"], ["Medium"])
        self.assertTrue(result["item_hints"][1]["has_slider"])
        self.assertTrue(mod.slider_bounds_coherent(result))

    def test_slider_bounds_need_one_independent_accessible_control(self):
        home, project = pages()
        result = run_child([home, project])
        for change in ({"numeric_now": None}, {"numeric_min": 3},
                       {"value_source": "input"}, {"role": "other"},
                       {"horizontal": False}):
            with self.subTest(change=change):
                changed = {**result, "sliders": [{**result["sliders"][0],
                                                  **change}]}
                self.assertFalse(mod.slider_bounds_coherent(changed))
        self.assertEqual((result["before_count"], result["after_count"]), (2, 2))

    def test_project_is_found_regardless_of_tab_order(self):
        home, project = pages()
        result = run_child([project, home])
        self.assertTrue(result["project_trigger_clicked"])
        self.assertTrue(result["urls_preserved"])

    def test_unexpected_draft_or_model_button_never_clicked(self):
        cases = ({"home_draft": False}, {"project_draft": False},
                 {"home_instant": True}, {"project_haspopup": None})
        for kwargs in cases:
            with self.subTest(kwargs=kwargs):
                home, project = pages(**kwargs)
                result = run_child([home, project])
                self.assertFalse(result["project_trigger_clicked"])
                self.assertEqual((home.clicks, project.clicks), (0, 0))

    def test_editor_shape_drift_is_reported(self):
        home, project = pages(shape_changes=True)
        result = run_child([home, project])
        self.assertTrue(result["project_trigger_clicked"])
        self.assertFalse(result["project_editor_shape_stable"])

    def test_wrong_page_count_does_not_click(self):
        home, project = pages()
        result = run_child([home, project, FakePicker()])
        self.assertFalse(result["exact_owner_pages"])
        self.assertEqual((project.clicks, home.clicks), (0, 0))

    def test_only_exact_trigger_click_and_escape_no_send(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count("trigger.click("), 1)
        self.assertEqual(mod.CHILD_PROBE.count('page.keyboard.press("Escape"'), 1)
        self.assertNotIn('page.keyboard.press("Escape",timeout=', mod.CHILD_PROBE)
        for forbidden in ("home.click(", ".fill(", ".goto(", ".new_page(",
                          ".select_option(", "send.click(", "document.cookie",
                          "localStorage", "page.content(", "screenshot(",
                          "browser.close(", "context.close(", "page.close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_menu_javascript_syntax_when_node_available(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node is unavailable")
        child = ast.parse(mod.CHILD_PROBE)
        fn = next(stmt for stmt in child.body
                  if isinstance(stmt, ast.FunctionDef)
                  and stmt.name == "inspect_menu")
        js = fn.body[0].value.args[0].value
        result = subprocess.run([node, "--check"], input="(" + js + ");\n",
                                text=True, capture_output=True, check=False,
                                timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_reject_untrusted_result_or_bad_release(self):
        import json
        valid = {key: False for key in mod.BOOL_FIELDS}
        valid.update({key: 0 for key in mod.COUNT_FIELDS})
        valid["modes"] = []
        valid["item_hints"] = []
        valid["sliders"] = []
        item = {"hints": ["Instant"], "role": "menuitem", "checked": False,
                "submenu": False, "has_slider": False,
                "has_text": True, "disabled": False}
        slider = {"role": "slider", "effort_hints": ["Instant"],
                  "nearby_hints": [], "numeric_value_present": True,
                  "value_source": "aria", "numeric_min": 0,
                  "numeric_now": 0, "numeric_max": 2,
                  "horizontal": True}
        for bad in ({**valid, "modes": ["private"]},
                    {**valid, "modes": ["High", "Instant"]},
                    {**valid, "project_draft_before": "private"},
                    {**valid, "popup_count": 100},
                    {**valid, "draft_content": "private"},
                    {**valid, "item_count": 1,
                     "item_hints": [{**item, "hints": ["SECRET"]}]},
                    {**valid, "item_count": 1,
                     "item_hints": [{**item, "hints": ["Medium", "Instant"]}]},
                    {**valid, "item_count": 1,
                     "item_hints": [{**item, "role": "arbitrary"}]},
                    {**valid, "item_count": 1,
                     "item_hints": [{**item, "has_slider": "true"}]},
                    {**valid, "slider_count": 1,
                     "sliders": [{**slider, "effort_hints": ["PRIVATE"]}]},
                    {**valid, "slider_count": 1,
                     "sliders": [{**slider, "role": "private"}]},
                    {**valid, "slider_count": 1,
                     "sliders": [{**slider, "nearby_hints": ["SECRET"]}]},
                    {**valid, "slider_count": 1,
                     "sliders": [{**slider, "numeric_now": 101}]},
                    {**valid, "slider_count": 1,
                     "sliders": [{**slider, "value_source": "private"}]},
                    {**valid, "slider_count": 1, "sliders": []}):
            with self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_PROJECT_PICKER_CHILD " + json.dumps(bad))
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("wrong production")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "wrong production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
