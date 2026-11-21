"""WEB-18: the unified picker is inspected without selecting or sending."""

from __future__ import annotations

from contextlib import redirect_stdout
import ast
import importlib.util
from io import StringIO
from pathlib import Path
import sys
from types import ModuleType, SimpleNamespace
import unittest
from unittest.mock import Mock, patch


SOURCE = Path(__file__).resolve().parents[1] / (
    "ops/admin-scripts/web18_picker_menu_readonly.py")
SPEC = importlib.util.spec_from_file_location("web18_picker_menu_readonly", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)


def valid_result():
    result = {key: False for key in mod.BOOL_FIELDS}
    result.update({key: 0 for key in mod.COUNT_FIELDS})
    result["modes"] = []
    return result


class FakePicker:
    def __init__(self, *, haspopup="menu", empty=True):
        self.haspopup = haspopup
        self.empty = empty
        self.clicks = 0
        self.escapes = 0
        self.url = "https://chatgpt.com/g/g-p-6afb16c6a7e4819188b93bda33bccf59-ai-agent-engine"
        self.keyboard = SimpleNamespace(press=self.press)
        self.trigger = SimpleNamespace(
            count=lambda: 1, is_visible=lambda: True,
            inner_text=lambda **kw: "Instant", get_attribute=self.attribute,
            click=self.click)
        self.editor = SimpleNamespace(count=lambda: 1,
                                      evaluate=self.editor_evaluate)

    def editor_evaluate(self, expression):
        if "editor_content_blank" in expression:
            return {"editor_content_blank": self.empty,
                    "editor_visible_blank": self.empty,
                    "editor_placeholder_marker": False,
                    "editor_empty_dom_marker": self.empty,
                    "editor_nonplaceholder_text_leaf": not self.empty,
                    "editor_direct_text_node": not self.empty,
                    "editor_child_count": 1}
        return self.empty

    def attribute(self, name):
        return {"aria-haspopup": self.haspopup,
                "aria-expanded": "true" if self.clicks and not self.escapes else "false"}.get(name)

    def click(self, **kw):
        self.clicks += 1
        if self.clicks != 1:
            raise AssertionError("picker trigger clicked more than once")

    def press(self, key, **kw):
        if key != "Escape":
            raise AssertionError("unexpected keyboard input")
        self.escapes += 1

    def locator(self, selector):
        if selector == 'button[aria-label="Select ChatGPT model"]':
            return self.trigger
        if selector == '[contenteditable="true"][role="textbox"]':
            return self.editor
        raise AssertionError("unexpected DOM selector")

    def evaluate(self, expression):
        if "popup_count:" in expression:
            if self.clicks != 1:
                raise AssertionError("menu opened without trigger click")
            return {"popup_count": 1, "item_count": 3,
                    "modes": ["Instant", "Medium", "High"]}
        if "() => ![..." in expression:
            return self.escapes == 1
        if ".length" in expression:
            return 0
        raise AssertionError("unexpected page evaluation")

    def wait_for_timeout(self, ms):
        if not 0 <= ms <= 1000:
            raise AssertionError("unbounded UI wait")


def run_child(page):
    module = ModuleType("playwright")
    sync_api = ModuleType("playwright.sync_api")
    browser = SimpleNamespace(contexts=[SimpleNamespace(pages=[page])])
    client = SimpleNamespace(chromium=SimpleNamespace(
        connect_over_cdp=lambda *args, **kwargs: browser))

    class Runtime:
        def __enter__(self):
            return client

        def __exit__(self, *_):
            return False

    sync_api.sync_playwright = Runtime
    output = StringIO()
    with patch.dict(sys.modules, {"playwright": module,
                                  "playwright.sync_api": sync_api}):
        with redirect_stdout(output):
            exec(compile(mod.CHILD_PROBE, "<bounded picker child>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class PickerMenuReadOnlyTests(unittest.TestCase):
    def test_child_opens_only_unique_trigger_then_escape(self):
        page = FakePicker()
        result = run_child(page)
        self.assertEqual((page.clicks, page.escapes), (1, 1))
        self.assertTrue(all(result[key] for key in (
            "one_context", "owner_project_tab", "trigger_closed", "trigger_clicked",
            "escape_sent", "popup_visible", "popup_closed", "url_unchanged",
            "label_unchanged", "editor_empty_before", "editor_empty_after")))
        self.assertEqual(result["modes"], ["Instant", "Medium", "High"])

    def test_owner_project_subroute_is_allowed_but_conversation_is_not(self):
        page = FakePicker()
        page.url += "/project"
        self.assertTrue(run_child(page)["owner_project_tab"])
        self.assertEqual((page.clicks, page.escapes), (1, 1))
        for path in ("/c/12345678-1234-1234-1234-123456789abc",
                     "/unrelated/c/draft"):
            foreign = FakePicker()
            foreign.url += path
            result = run_child(foreign)
            self.assertFalse(result["owner_project_tab"])
            self.assertEqual((foreign.clicks, foreign.escapes), (0, 0))
        foreign = FakePicker()
        foreign.url = foreign.url.replace("g-p-6afb16c6a7e4819188b93bda33bccf59",
                                          "g-p-00000000000000000000000000000000")
        self.assertFalse(run_child(foreign)["owner_project_tab"])
        self.assertEqual(foreign.clicks, 0)

    def test_unverified_trigger_or_draft_never_clicked(self):
        for page in (FakePicker(haspopup=None), FakePicker(empty=False)):
            with self.subTest(page=page.haspopup):
                result = run_child(page)
                self.assertEqual((page.clicks, page.escapes), (0, 0))
                self.assertFalse(result["trigger_clicked"])

    def test_child_code_has_only_exact_model_trigger_click_and_escape(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count("trigger.click("), 1)
        self.assertEqual(mod.CHILD_PROBE.count('page.keyboard.press("Escape"'), 1)
        self.assertIn('button[aria-label="Select ChatGPT model"]', mod.CHILD_PROBE)
        self.assertIn("aria-haspopup", mod.CHILD_PROBE)
        self.assertIn("editor_empty_before", mod.CHILD_PROBE)
        self.assertIn("editor_visible_blank", mod.CHILD_PROBE)
        self.assertIn("editor_nonplaceholder_text_leaf", mod.CHILD_PROBE)
        for forbidden in ("page.goto(", ".new_page(", ".fill(", ".select_option(",
                          "send.click(", "document.cookie", "localStorage",
                          "sessionStorage", "page.content(", "screenshot(",
                          "browser.close(", "context.close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_rejects_unreviewed_or_oversized_browser_values(self):
        import json
        for payload in (
            {**valid_result(), "modes": ["secret"]},
            {**valid_result(), "modes": ["High", "Instant"]},
            {**valid_result(), "modes": ["Instant", "Instant"]},
            {**valid_result(), "page_count": 100},
            {**valid_result(), "extra_chat_text": "secret"},
            {**valid_result(), "trigger_clicked": 1},
            {**valid_result(), "editor_child_count": 100},
            {**valid_result(), "editor_visible_blank": "draft"},
        ):
            with self.subTest(payload=payload), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_CHILD_PICKER " + json.dumps(payload))

    def test_bad_baseline_holds_before_any_browser_connection(self):
        baseline = Mock()
        baseline.baseline.side_effect = RuntimeError("wrong production")
        with patch.object(mod, "module", return_value=baseline):
            with self.assertRaisesRegex(RuntimeError, "wrong production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
