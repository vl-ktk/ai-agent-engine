"""The owner's GPT-6 slider must return to Instant even after a UI error."""

from __future__ import annotations

import ast
from contextlib import redirect_stdout
import importlib.util
from io import StringIO
import json
from pathlib import Path
import shutil
import subprocess
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_slider_mapping_reversible.py")
SPEC = importlib.util.spec_from_file_location("web18_slider_mapping_reversible", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


class FakePage:
    def __init__(self, *, home=False, value=0, family=True,
                 fail_after_arrow=False, weird_middle=False):
        self.home = home
        self.value = value
        self.family = family
        self.fail_after_arrow = fail_after_arrow
        self.weird_middle = weird_middle
        self.open = False
        self.clicks = 0
        self.keys = []
        self.escapes = 0
        self.url = ("https://chatgpt.com/" if home else
                    "https://chatgpt.com/g/"
                    "g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine")
        self.keyboard = SimpleNamespace(press=self.escape)
        self.trigger = SimpleNamespace(
            count=lambda: 1, is_visible=lambda: True,
            inner_text=self.label, get_attribute=self.trigger_attribute,
            click=self.click)
        self.editor = SimpleNamespace(count=lambda: 1,
                                      evaluate=self.editor_evaluate)
        self.slider = SimpleNamespace(count=lambda: int(self.open),
                                      is_visible=lambda: self.open,
                                      get_attribute=self.slider_attribute,
                                      press=self.slider_press)

    def label(self, **_):
        if self.home:
            return "GPT-6"
        if self.weird_middle and self.value == 1:
            return "Unrecognized label"
        return {0: "Instant", 1: "Medium", 2: "High"}.get(self.value, "other")

    def trigger_attribute(self, name):
        return {"aria-haspopup": "menu",
                "aria-expanded": "true" if self.open else "false"}.get(name)

    def slider_attribute(self, name):
        return {"aria-valuemin": "0", "aria-valuemax": "2",
                "aria-valuenow": str(self.value),
                "aria-orientation": "horizontal"}.get(name)

    def click(self, **_):
        self.clicks += 1
        if self.open:
            raise AssertionError("not allowed to click open menu")
        self.open = True

    def slider_press(self, key, **_):
        if not self.open:
            raise AssertionError("slider must be in open menu")
        if key not in ("ArrowRight", "Home"):
            raise AssertionError("unexpected slider key")
        self.keys.append(key)
        self.value = 0 if key == "Home" else min(2, self.value + 1)
        if key == "ArrowRight" and self.fail_after_arrow:
            self.fail_after_arrow = False
            raise RuntimeError("UI re-rendered after arrow")

    def escape(self, key, **_):
        if key != "Escape":
            raise AssertionError("unexpected page key")
        self.escapes += 1
        self.open = False

    def editor_evaluate(self, expression):
        return [18, 1] if "childElementCount" in expression else True

    def locator(self, selector):
        if selector == 'button[aria-label="Select ChatGPT model"]':
            return self.trigger
        if selector == '[contenteditable="true"][role="textbox"]':
            return self.editor
        if '[role="slider"]' in selector:
            return self.slider
        raise AssertionError("unexpected selector: " + selector)

    def evaluate(self, expression):
        if "const chosen" in expression:
            return self.open and self.family
        if "getComputedStyle" in expression:
            return int(self.open)
        raise AssertionError("unexpected evaluation")

    def wait_for_timeout(self, ms):
        if not 0 <= ms <= 1000:
            raise AssertionError("unbounded wait")


def run_child(pages):
    playwright = ModuleType("playwright")
    sync_api = ModuleType("playwright.sync_api")
    context = SimpleNamespace(pages=list(pages))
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
            exec(compile(mod.CHILD_PROBE, "<slider mapping probe>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class SliderMappingReversibleTests(unittest.TestCase):
    def test_two_steps_then_restores_exact_instant(self):
        home, project = FakePage(home=True), FakePage()
        result = run_child([home, project])
        self.assertTrue(all(result[key] for key in mod.BOOLS
                            if key != "restore_reopened"))
        self.assertEqual((result["position_one"], result["position_two"]),
                         (1, 2))
        self.assertEqual((result["mode_one"], result["mode_two"]),
                         ("Medium", "High"))
        self.assertEqual(project.keys, ["ArrowRight", "ArrowRight", "Home"])
        self.assertEqual(project.value, 0)
        self.assertEqual((project.clicks, project.escapes), (3, 3))
        self.assertEqual(home.clicks, 0)

    def test_unknown_middle_label_aborts_second_arrow_and_restores(self):
        project = FakePage(weird_middle=True)
        result = run_child([FakePage(home=True), project])
        self.assertEqual((result["position_one"], result["mode_one"]),
                         (1, "unknown"))
        self.assertFalse(result["second_arrow_sent"])
        self.assertEqual(project.keys, ["ArrowRight", "Home"])
        self.assertEqual(project.value, 0)
        self.assertTrue(result["slider_restored"])
        self.assertTrue(result["trigger_restored"])

    def test_wrong_initial_position_does_not_change_slider(self):
        project = FakePage(value=1)
        result = run_child([FakePage(home=True), project])
        self.assertFalse(result["slider_initially_zero"])
        self.assertEqual(project.keys, [])
        self.assertEqual(project.value, 1)
        self.assertEqual((project.clicks, project.escapes), (0, 0))

    def test_exception_after_first_arrow_still_restores(self):
        project = FakePage(fail_after_arrow=True)
        result = run_child([FakePage(home=True), project])
        self.assertEqual(project.keys, ["ArrowRight", "Home"])
        self.assertEqual(project.value, 0)
        self.assertTrue(result["slider_restored"])
        self.assertTrue(result["trigger_restored"])
        self.assertFalse(result["second_arrow_sent"])

    def test_wrong_model_or_tabs_never_moves_slider(self):
        project = FakePage(family=False)
        result = run_child([FakePage(home=True), project])
        self.assertFalse(result["gpt6_initially_selected"])
        self.assertEqual(project.keys, [])
        extra = FakePage()
        project = FakePage()
        result = run_child([FakePage(home=True), project, extra])
        self.assertFalse(result["exact_owner_pages"])
        self.assertEqual(project.clicks, 0)

    def test_never_types_sends_or_leaves_original_tabs(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count('press("ArrowRight"'), 2)
        self.assertEqual(mod.CHILD_PROBE.count('press("Home"'), 1)
        self.assertEqual(mod.CHILD_PROBE.count('page.keyboard.press("Escape"'), 3)
        for forbidden in (".fill(", ".goto(", ".new_page(", ".select_option(",
                          "send.click(", "page.content(", "screenshot(",
                          "document.cookie", "localStorage", "sessionStorage",
                          ".close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_menu_javascript_syntax_when_node_available(self):
        node = shutil.which("node")
        if node is None:
            self.skipTest("Node unavailable")
        child = ast.parse(mod.CHILD_PROBE)
        fn = next(stmt for stmt in child.body if isinstance(stmt, ast.FunctionDef)
                  and stmt.name == "gpt6_checked")
        js = fn.body[0].value.args[0].value
        result = subprocess.run([node, "--check"], input="(" + js + ");\n",
                                capture_output=True, text=True, check=False,
                                timeout=5)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_parser_rejects_raw_content_and_fake_modes(self):
        valid = {key: False for key in mod.BOOLS}
        valid.update(before_count=0, after_count=0,
                     position_one=-1, position_two=-1,
                     mode_one="unknown", mode_two="unknown")
        for bad in ({**valid, "mode_one": "SECRET"},
                    {**valid, "position_two": 3},
                    {**valid, "before_count": 101},
                    {**valid, "slider_restored": "true"},
                    {**valid, "draft_text": "private"}):
            with self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_SLIDER_MAPPING_CHILD " + json.dumps(bad))

    def test_main_requires_exact_release(self):
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("wrong production")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "wrong production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
