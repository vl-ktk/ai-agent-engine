"""Temporary menu inspection must preserve existing browser pages and draft."""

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
    "ops/admin-scripts/web18_picker_temporary_tab.py")
SPEC = importlib.util.spec_from_file_location("web18_picker_temporary_tab", SOURCE)
assert SPEC and SPEC.loader
mod = importlib.util.module_from_spec(SPEC)
SPEC.loader.exec_module(mod)
PROJECT = "g-p-6afb16c6a7e4819188b93bda33bccf59"


class FakeLocator:
    def __init__(self, *, editor=False, text_present=False, selected="Instant"):
        self.editor = editor
        self.text_present = text_present
        self.selected = selected
        self.clicks = 0

    def count(self):
        return 1

    def evaluate(self, expression):
        if self.editor:
            return self.text_present if "!!" in expression else not self.text_present
        raise AssertionError("non-editor inspected as text")

    def wait_for(self, *, state, timeout):
        if state != "visible" or timeout > 15000:
            raise AssertionError("unexpected element wait")

    def is_visible(self):
        return True

    def inner_text(self, **kwargs):
        return self.selected

    def get_attribute(self, name):
        return {"aria-haspopup": "menu", "aria-expanded": "false"}[name]

    def click(self, **kwargs):
        self.clicks += 1
        if self.clicks != 1:
            raise AssertionError("unexpected second model-menu click")


class FakePage:
    def __init__(self, url, *, draft=False, ctx=None):
        self.url = url
        self.ctx = ctx
        self.editor = FakeLocator(editor=True, text_present=draft)
        self.trigger = FakeLocator()
        self.escapes = 0
        self.closed = False
        self.keyboard = SimpleNamespace(press=self.press)

    def locator(self, selector):
        if selector == '[contenteditable="true"][role="textbox"]':
            return self.editor
        if selector == 'button[aria-label="Select ChatGPT model"]':
            return self.trigger
        raise AssertionError("unreviewed locator")

    def goto(self, url, *, wait_until, timeout):
        if (url != "https://chatgpt.com/g/" + PROJECT
                or wait_until != "domcontentloaded" or timeout > 20000):
            raise AssertionError("unreviewed navigation")
        if self.ctx is not None and self.ctx.navigation_fails:
            raise TimeoutError("synthetic navigation failure")
        self.url = url

    def wait_for_timeout(self, ms):
        if ms > 1000:
            raise AssertionError("unbounded UI wait")

    def press(self, key, *, timeout):
        if key != "Escape" or timeout > 3500:
            raise AssertionError("unreviewed keyboard input")
        self.escapes += 1

    def evaluate(self, expression):
        if "popup_count:" in expression:
            return {"popup_count": 1, "menu_item_count": 3,
                    "modes": ["Instant", "Medium", "High"]}
        if "() => ![..." in expression:
            return self.escapes == 1
        raise AssertionError("unreviewed page evaluation")

    def close(self, *, run_before_unload=False):
        if self.ctx is None or run_before_unload:
            raise AssertionError("attempt to close an original user tab")
        self.closed = True
        self.ctx.pages.remove(self)


class FakeContext:
    def __init__(self, *, original_draft=True, temporary_draft=False,
                 original_project=True, navigation_fails=False):
        self.pages = [FakePage("https://chatgpt.com/")]
        if original_project:
            self.pages.append(FakePage(
                "https://chatgpt.com/g/" + PROJECT + "-ai-agent-engine/project",
                draft=original_draft))
        self.temporary_draft = temporary_draft
        self.navigation_fails = navigation_fails
        self.new_pages = []

    def new_page(self):
        result = FakePage("about:blank", draft=self.temporary_draft, ctx=self)
        self.new_pages.append(result)
        self.pages.append(result)
        return result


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
            exec(compile(mod.CHILD_PROBE, "<temporary picker>", "exec"),
                 {"__name__": "__main__"})
    return mod.parse_child(output.getvalue())


class TemporaryPickerTests(unittest.TestCase):
    def test_one_temporary_page_is_closed_and_original_draft_remains(self):
        context = FakeContext()
        originals = list(context.pages)
        result = run_child(context)
        self.assertEqual(context.pages, originals)
        self.assertEqual(len(context.new_pages), 1)
        self.assertTrue(context.new_pages[0].closed)
        self.assertEqual(context.new_pages[0].trigger.clicks, 1)
        self.assertEqual(context.new_pages[0].escapes, 1)
        self.assertEqual(result["modes"], ["Instant", "Medium", "High"])
        self.assertTrue(all(result[key] for key in mod.BOOL_FIELDS))
        self.assertEqual(result["remaining_page_count"], 2)

    def test_temporary_draft_blocks_picker_and_still_closes_only_temp(self):
        context = FakeContext(temporary_draft=True)
        result = run_child(context)
        self.assertEqual(len(context.pages), 2)
        self.assertEqual(len(context.new_pages), 1)
        self.assertTrue(context.new_pages[0].closed)
        self.assertEqual(context.new_pages[0].trigger.clicks, 0)
        self.assertFalse(result["temporary_editor_empty"])

    def test_wrong_original_project_or_missing_draft_creates_no_tab(self):
        for context in (FakeContext(original_project=False),
                        FakeContext(original_draft=False)):
            with self.subTest(context=context):
                result = run_child(context)
                self.assertEqual(context.new_pages, [])
                self.assertFalse(result["temporary_created"])

    def test_navigation_failure_still_closes_only_temporary_page(self):
        context = FakeContext(navigation_fails=True)
        originals = list(context.pages)
        result = run_child(context)
        self.assertEqual(context.pages, originals)
        self.assertTrue(context.new_pages[0].closed)
        self.assertFalse(result["picker_clicked"])
        self.assertTrue(result["original_tabs_preserved"])

    def test_strict_child_has_one_pinned_navigation_and_no_send(self):
        ast.parse(mod.CHILD_PROBE)
        self.assertEqual(mod.CHILD_PROBE.count("context.new_page("), 1)
        self.assertEqual(mod.CHILD_PROBE.count("temp.goto("), 1)
        self.assertEqual(mod.CHILD_PROBE.count("trigger.click("), 1)
        self.assertEqual(mod.CHILD_PROBE.count('temp.keyboard.press("Escape"'), 1)
        self.assertEqual(mod.CHILD_PROBE.count("temp.close("), 1)
        self.assertIn('url="https://chatgpt.com/g/"+project', mod.CHILD_PROBE)
        for forbidden in ("send.click(", ".fill(", ".select_option(",
                          "browser.close(", "context.close(", "document.cookie",
                          "localStorage", "sessionStorage", "page.content(",
                          "screenshot(", "original.close("):
            self.assertNotIn(forbidden, mod.CHILD_PROBE)

    def test_parser_rejects_untrusted_values(self):
        import json
        valid = {key: False for key in mod.BOOL_FIELDS}
        valid.update({key: 0 for key in mod.COUNT_FIELDS})
        valid["modes"] = []
        for result in (
            {**valid, "modes": ["PRIVATE"]},
            {**valid, "modes": ["High", "Instant"]},
            {**valid, "modes": ["Instant", "Instant"]},
            {**valid, "original_draft_text": "private"},
            {**valid, "original_page_count": 999},
            {**valid, "temporary_closed": 1},
        ):
            with self.subTest(result=result), self.assertRaises(RuntimeError):
                mod.parse_child("WEB18_TEMP_PICKER_CHILD " + json.dumps(result))

    def test_bad_release_holds_before_attaching_to_browser(self):
        fake = Mock()
        fake.baseline.side_effect = RuntimeError("wrong production release")
        with patch.object(mod, "module", return_value=fake):
            with self.assertRaisesRegex(RuntimeError, "wrong production"):
                mod.main()


if __name__ == "__main__":
    unittest.main()
