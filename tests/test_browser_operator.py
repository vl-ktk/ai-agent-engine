"""Offline fake-Chrome tests: no real session, browser send, or API access."""

import unittest
from pathlib import Path
import tempfile
import json

from ai_agent_engine.browser_operator import (
    BrowserHold, BrowserOperator, BrowserPolicy, browser_tool_definitions,
    task_permission_browser_runner,
)
from ai_agent_engine.task_api import OwnerScope, TaskInbox, parse_submission
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from ai_agent_engine.task_state import TaskState
from ai_agent_engine.task_storage import SQLiteTaskStore


class FakeLocator:
    def __init__(self, *, count=1, visible=True, tree="- button 'Open'", kind="text"):
        self._count = count
        self._visible = visible
        self._tree = tree
        self._kind = kind
        self.actions = []

    def count(self):
        return self._count

    def is_visible(self):
        return self._visible

    def aria_snapshot(self, timeout=None):
        return self._tree

    def get_attribute(self, name):
        return self._kind if name == "type" else None

    def click(self, timeout=None):
        self.actions.append(("click",))

    def fill(self, value, timeout=None):
        self.actions.append(("fill", value))

    def hover(self, timeout=None):
        self.actions.append(("hover",))

    def select_option(self, value, timeout=None):
        self.actions.append(("choose", value))

    def check(self, timeout=None):
        self.actions.append(("check",))

    def uncheck(self, timeout=None):
        self.actions.append(("uncheck",))


class FakeKeyboard:
    def __init__(self):
        self.actions = []

    def press(self, key):
        self.actions.append(key)


class FakeMouse:
    def __init__(self):
        self.actions = []

    def wheel(self, dx, dy):
        self.actions.append(("wheel", dx, dy))

    def click(self, x, y):
        self.actions.append(("click", x, y))


class FakePage:
    def __init__(self, url="about:blank", *, tree="- button 'Open'"):
        self.url = url
        self._closed = False
        self._locator = FakeLocator(tree=tree)
        self.keyboard = FakeKeyboard()
        self.mouse = FakeMouse()
        self.viewport_size = {"width": 800, "height": 600}
        self.last_navigation = None

    def is_closed(self):
        return self._closed

    def close(self):
        self._closed = True

    def goto(self, url, **kwargs):
        self.last_navigation = url
        self.url = url

    def go_back(self, **kwargs):
        self.url = "https://example.com/previous"

    def go_forward(self, **kwargs):
        self.url = "https://example.com/next"

    def get_by_role(self, role, name, exact):
        assert exact
        return self._locator

    def locator(self, selector):
        assert selector == "body"
        return self._locator

    def screenshot(self, **kwargs):
        return b"\x89PNG\r\n\x1a\n" + b"testbytes"

    def evaluate(self, code):
        assert code == "() => ({width: innerWidth, height: innerHeight})"
        return {"width": 800, "height": 600}

    def wait_for_timeout(self, milliseconds):
        self.last_wait = milliseconds


class FakeContext:
    def __init__(self, *original):
        self.pages = list(original)

    def new_page(self):
        page = FakePage()
        self.pages.append(page)
        return page


def approved(_intent):
    return True


class BrowserOperatorTests(unittest.TestCase):
    def setUp(self):
        self.original = FakePage("https://example.com/original?draft=secret")
        self.foreign = FakePage("https://private.example.com/tokens")
        self.context = FakeContext(self.original, self.foreign)
        self.policy = BrowserPolicy(("example.com", "github.com"))
        self.driver = BrowserOperator(self.context, self.policy, authorize=approved)

    def assert_hold(self, code, operation):
        with self.assertRaises(BrowserHold) as cm:
            operation()
        self.assertEqual(cm.exception.code, code)

    def test_only_explicit_hosts_and_loopback_cdp(self):
        for hosts in ((), ("*.example.com",), ("EXAMPLE.COM",),
                      ("example.com", "example.com"), ("bad..example.com",)):
            with self.subTest(hosts=hosts), self.assertRaises(ValueError):
                BrowserPolicy(hosts)
        for endpoint in ("http://0.0.0.0:9222", "http://localhost:9222",
                         "https://127.0.0.1:9222", "http://127.0.0.1:80"):
            with self.subTest(endpoint=endpoint), self.assertRaises(ValueError):
                BrowserPolicy(("example.com",), cdp_endpoint=endpoint)

    def test_tab_inventory_hides_private_pages_urls_and_titles(self):
        inventory = self.driver.tabs()
        self.assertEqual(len(inventory), 1)
        self.assertEqual(inventory[0]["host"], "example.com")
        self.assertNotIn("url", inventory[0])
        self.assertNotIn("draft", str(inventory))
        self.assertNotIn("private", str(inventory))

    def test_protected_host_gate_filters_readonly_tab_inventory(self):
        context = FakeContext(FakePage("https://chatgpt.com/"))
        browser = BrowserOperator(context, BrowserPolicy(("chatgpt.com",)),
                                  authorize=approved)
        self.assertEqual(browser.tabs(), ())
        with self.assertRaises(BrowserHold) as cm:
            browser.select_tab("tab-1")
        self.assertEqual(cm.exception.code, "POLICY_HOLD")

    def test_original_can_be_observed_not_mutated(self):
        self.driver.select_tab("tab-1")
        self.assertIn("Open", self.driver.snapshot()["untrusted_accessibility"])
        self.assert_hold("ORIGINAL_TAB_PROTECTED",
                         lambda: self.driver.click("button", "Open"))
        self.assert_hold("ORIGINAL_TAB_PROTECTED",
                         lambda: self.driver.navigate("https://github.com/"))
        self.assert_hold("ORIGINAL_TAB_PROTECTED",
                         lambda: self.driver.close_tab("tab-1"))
        self.assertFalse(self.original.is_closed())
        self.assertEqual(self.original.url, "https://example.com/original?draft=secret")

    def test_unknown_and_foreign_tabs_denied(self):
        self.assert_hold("OUT_OF_SCOPE", lambda: self.driver.select_tab("tab-2"))
        self.assert_hold("UNKNOWN_TAB", lambda: self.driver.select_tab("tab-999"))
        self.assert_hold("NO_SELECTED_TAB", self.driver.snapshot)

    def test_new_tabs_navigation_and_safe_close(self):
        opened = self.driver.open_tab("https://github.com/vl-ktk/ai-agent-engine")
        tab_id = opened["tab_id"]
        self.assertEqual(opened["status"], "OPENED")
        self.assertIn(tab_id, self.driver._managed)
        self.assertEqual(self.driver._current()[2], "github.com")
        self.assertEqual(self.driver.navigate("https://example.com/docs")["host"],
                         "example.com")
        self.assertEqual(self.driver.history("back")["status"], "NAVIGATED")
        self.assertEqual(self.driver.history("forward")["status"], "NAVIGATED")
        self.assertEqual(self.driver.close_tab(tab_id)["status"], "CLOSED")
        self.assertIsNone(self.driver._active)
        self.assertFalse(self.original.is_closed())

    def test_navigation_rejects_cross_host_query_tricks(self):
        for url in ("http://example.com/", "https://private.example.com/",
                    "https://example.com.evil.com/", "https://example.com@evil.com/",
                    "https://example.com:444/", "file:///etc/passwd",
                    "javascript:alert(1)", "https://user:pass@example.com/"):
            with self.subTest(url=url):
                self.assert_hold("OUT_OF_SCOPE", lambda: self.driver.open_tab(url))

    def test_exact_project_url_scope_blocks_other_projects_same_host(self):
        policy = BrowserPolicy(("github.com",), allowed_url_prefixes=(
            "https://github.com/vl-ktk/ai-agent-engine",))
        driver = BrowserOperator(FakeContext(), policy, authorize=approved)
        driver.open_tab("https://github.com/vl-ktk/ai-agent-engine/issues?q=1")
        self.assert_hold("OUT_OF_SCOPE", lambda: driver.navigate(
            "https://github.com/vl-ktk/other-project"))
        self.assert_hold("OUT_OF_SCOPE", lambda: driver.open_tab(
            "https://github.com/vl-ktk/ai-agent-engine-private"))
        self.assert_hold("OUT_OF_SCOPE", lambda: driver.open_tab(
            "https://github.com/vl-ktk/ai-agent-engine/%2e%2e/other"))
        self.assertEqual(driver._current()[2], "github.com")

    def test_route_scope_must_be_canonical_and_owner_supplied(self):
        for prefix in ("http://github.com/repo", "https://github.com/repo?x=y",
                       "https://github.com/repo/../other", "https://github.com/repo/%2e",
                       "https://other.example.com/repo", "https://github.com//repo"):
            with self.subTest(prefix=prefix), self.assertRaises(ValueError):
                BrowserPolicy(("github.com",), allowed_url_prefixes=(prefix,))

    def test_default_deny_mutations_even_on_managed_tabs(self):
        safe = BrowserOperator(FakeContext(), self.policy)
        self.assert_hold("ACTION_NOT_APPROVED",
                         lambda: safe.open_tab("https://example.com/"))
        self.assertEqual(len(safe.tabs()), 0)

    def test_protected_chatgpt_requires_independent_gate(self):
        policy = BrowserPolicy(("chatgpt.com",))
        protected = BrowserOperator(FakeContext(FakePage(
            "https://chatgpt.com/g/project/c/conversation")), policy,
            authorize=approved)
        self.assert_hold("POLICY_HOLD", lambda: protected.select_tab("tab-1"))
        self.assert_hold("POLICY_HOLD", lambda: protected.open_tab(
            "https://chatgpt.com/"))
        granted = BrowserOperator(FakeContext(FakePage("https://chatgpt.com/")),
                                  policy, authorize=approved,
                                  protected_host_gate=lambda h: h == "chatgpt.com")
        self.assertEqual(granted.select_tab("tab-1")["status"], "SELECTED")
        # A policy gate does not grant write access to original tabs.
        self.assert_hold("ORIGINAL_TAB_PROTECTED",
                         lambda: granted.click("button", "Open"))

    def test_semantic_actions_and_failures(self):
        self.driver.open_tab("https://example.com/")
        self.assertEqual(self.driver.click("button", "Open")["status"],
                         "CLICK_ATTEMPTED")
        self.assertEqual(self.driver.fill("textbox", "Prompt", "hello")["status"],
                         "FILL_ATTEMPTED")
        self.assertEqual(self.driver.press("Tab")["status"], "PRESS_ATTEMPTED")
        self.assertEqual(self.driver.scroll(0, 500)["status"], "SCROLL_ATTEMPTED")
        current = self.driver._current()[1]
        self.assertEqual(current._locator.actions,
                         [("click",), ("fill", "hello")])
        self.assertEqual(current.keyboard.actions, ["Tab"])
        self.assertEqual(current.mouse.actions, [("wheel", 0, 500)])
        self.assert_hold("INVALID_KEY", lambda: self.driver.press("ControlOrMeta+L"))
        self.assert_hold("INVALID_SCROLL", lambda: self.driver.scroll(9999, 0))
        self.assert_hold("INVALID_INPUT", lambda: self.driver.fill(
            "textbox", "Prompt", "x" * 20_001))
        current._locator._count = 2
        self.assert_hold("AMBIGUOUS_TARGET",
                         lambda: self.driver.click("button", "Open"))
        current._locator._count = 1
        current._locator._kind = "password"
        self.assert_hold("SENSITIVE_INPUT_HOLD", lambda: self.driver.fill(
            "textbox", "Password", "secret"))

    def test_full_control_semantics_hover_choose_check_wait(self):
        self.driver.open_tab("https://example.com/")
        self.assertEqual(self.driver.hover("button", "Menu")["status"],
                         "HOVER_ATTEMPTED")
        self.assertEqual(self.driver.choose("City", "Kyiv")["status"],
                         "CHOOSE_ATTEMPTED")
        self.assertEqual(self.driver.check("checkbox", "Allow", True)["status"],
                         "CHECK_ATTEMPTED")
        self.assertEqual(self.driver.check("checkbox", "Allow", False)["status"],
                         "CHECK_ATTEMPTED")
        self.assertEqual(self.driver.wait(0)["status"], "WAITED")
        self.assert_hold("INVALID_WAIT", lambda: self.driver.wait(4000))
        self.assert_hold("INVALID_INPUT", lambda: self.driver.check(
            "radio", "No", False))
        page = self.driver._current()[1]
        self.assertEqual(page._locator.actions,
                         [("hover",), ("choose", "Kyiv"), ("check",), ("uncheck",)])
        self.assertEqual(page.last_wait, 0)

    def test_type_confusion_never_runs_an_action(self):
        self.driver.open_tab("https://example.com/")
        for action in (
            lambda: self.driver.select_tab([]),
            lambda: self.driver.close_tab([]),
            lambda: self.driver.click([], "Open"),
            lambda: self.driver.press([]),
            lambda: self.driver.scroll(True, 2),
            lambda: self.driver.check("checkbox", "X", 1),
        ):
            with self.subTest(action=action):
                with self.assertRaises(BrowserHold):
                    action()

    def test_screenshot_bound_visual_click_one_shot(self):
        self.driver.open_tab("https://example.com/")
        snap = self.driver.screenshot()
        self.assertEqual(len(snap["sha256"]), 64)
        self.assertNotIn("testbytes", str(snap))
        self.assertEqual(self.driver.visual_click(snap["screenshot_id"], 20, 30)
                         ["status"], "CLICK_ATTEMPTED")
        self.assert_hold("STALE_VISUAL_TARGET", lambda: self.driver.visual_click(
            snap["screenshot_id"], 21, 31))

    def test_screenshot_in_existing_chrome_without_fixed_viewport(self):
        self.driver.open_tab("https://example.com/")
        self.driver._current()[1].viewport_size = None
        snap = self.driver.screenshot()
        self.assertEqual(len(snap["screenshot_id"]), 32)
        self.assertEqual(self.driver.visual_click(snap["screenshot_id"], 100, 500)
                         ["status"], "CLICK_ATTEMPTED")

    def test_visual_click_invalidated_by_navigation_tab_switch_and_bounds(self):
        self.driver.open_tab("https://example.com/")
        snap = self.driver.screenshot()
        self.assert_hold("STALE_VISUAL_TARGET", lambda: self.driver.visual_click(
            snap["screenshot_id"], 900, 10))
        self.driver.select_tab("tab-1")
        self.driver.select_tab("tab-3")
        self.assert_hold("STALE_VISUAL_TARGET", lambda: self.driver.visual_click(
            snap["screenshot_id"], 1, 1))
        snap = self.driver.screenshot()
        self.driver.navigate("https://example.com/other")
        self.assert_hold("STALE_VISUAL_TARGET", lambda: self.driver.visual_click(
            snap["screenshot_id"], 1, 1))

    def test_snapshot_truncation_is_labeled_untrusted(self):
        driver = BrowserOperator(FakeContext(), BrowserPolicy(
            ("example.com",), max_snapshot_chars=1024), authorize=approved)
        driver.open_tab("https://example.com/")
        driver._current()[1]._locator._tree = "untrusted " * 200
        result = driver.snapshot()
        self.assertTrue(result["truncated"])
        self.assertEqual(len(result["untrusted_accessibility"]), 1024)

    def test_unknown_tools_and_unexpected_arguments_denied(self):
        self.assert_hold("INVALID_TOOL_CALL", lambda: self.driver.tool_call(
            "eval", {"script": "return document.cookie"}))
        self.assert_hold("INVALID_TOOL_CALL", lambda: self.driver.tool_call(
            "browser_snapshot", {"url": "https://example.com"}))
        self.assert_hold("INVALID_TOOL_CALL", lambda: self.driver.tool_call(
            "browser_navigate", {}))
        self.assertEqual(len(self.driver.tool_call("browser_tabs", {})), 1)

    def test_all_17_tools_are_discoverable_with_strict_schemas(self):
        specs = browser_tool_definitions()
        self.assertEqual(len(specs), 17)
        self.assertEqual(len({spec["name"] for spec in specs}), 17)
        self.assertTrue(all(spec["parameters"]["additionalProperties"] is False
                            for spec in specs))
        fill = next(spec for spec in specs if spec["name"] == "browser_fill")
        self.assertEqual(fill["parameters"]["required"], ["role", "name", "value"])

    def test_new_tab_redirect_does_not_leak_or_survive(self):
        class RedirectPage(FakePage):
            def goto(self, url, **kwargs):
                self.url = "https://private.example.com/"

        class RedirectContext(FakeContext):
            def new_page(self):
                page = RedirectPage()
                self.pages.append(page)
                return page

        context = RedirectContext(self.original)
        driver = BrowserOperator(context, self.policy, authorize=approved)
        self.assert_hold("OUT_OF_SCOPE", lambda: driver.open_tab(
            "https://example.com/start"))
        self.assertTrue(context.pages[-1].is_closed())
        self.assertFalse(self.original.is_closed())

    def test_tab_limit_and_approval_callback_failure(self):
        driver = BrowserOperator(FakeContext(), BrowserPolicy(
            ("example.com",), max_tabs=1), authorize=approved)
        driver.open_tab("https://example.com/")
        self.assert_hold("TAB_LIMIT", lambda: driver.open_tab("https://example.com/"))
        def broken(_intent):
            raise RuntimeError("private authorization failure")
        driver = BrowserOperator(FakeContext(), self.policy, authorize=broken)
        self.assert_hold("ACTION_NOT_APPROVED", lambda: driver.open_tab(
            "https://example.com/"))

    def test_untrusted_effect_runner_cannot_double_execute(self):
        def duplicate(_intent, effect):
            effect()
            effect()
        driver = BrowserOperator(self.context, self.policy, execute_effect=duplicate)
        self.assert_hold("DUPLICATE_ACTION", lambda: driver.open_tab(
            "https://example.com/new"))
        self.assertFalse(self.original.is_closed())
        self.assertTrue(self.context.pages[-1].is_closed())


class BrowserTaskGateIntegrationTests(unittest.TestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ae-browser-gate-")
        root = Path(self.temp.name)
        (root / "workspace" / "slot").mkdir(parents=True)
        (root / "workspace").chmod(0o700)
        (root / "workspace" / "slot").chmod(0o700)
        self.scope = OwnerScope("owner-browser", frozenset({"project-browser"}))
        self.inbox = TaskInbox(store=SQLiteTaskStore(root / "task.sqlite3"),
                               workspace_root=WorkspaceRoot(root / "workspace"))
        submission = parse_submission(json.dumps({
            "project_id": "project-browser", "title": "Generic browser tools",
            "prompt": "Offline fake browser acceptance",
        }).encode())
        self.task_id = self.inbox.accept(submission, self.scope).task_id
        self.inbox.claim_task(self.task_id, "worker-browser", "slot", self.scope)
        self.inbox.transition_state(self.task_id, TaskState.RUNNING, self.scope,
                                    actor_id="worker-browser")

    def tearDown(self):
        self.inbox.close()
        self.temp.cleanup()

    def make_driver(self, *, granted=False):
        grants = ((ActionGrant(self.task_id, "worker-browser",
                               ProtectedAction.EXTERNAL_REQUEST),) if granted else ())
        gate = TaskPermissionGate(self.inbox, grants=grants)
        runner = task_permission_browser_runner(gate, self.scope,
                                                self.task_id, "worker-browser")
        return BrowserOperator(FakeContext(), BrowserPolicy(("example.com",)),
                               execute_effect=runner), gate

    def test_external_side_effect_denied_and_durably_audited(self):
        driver, gate = self.make_driver()
        with self.assertRaises(BrowserHold) as cm:
            driver.open_tab("https://example.com/new")
        self.assertEqual(cm.exception.code, "ACTION_NOT_APPROVED")
        self.assertEqual(len(driver.tabs()), 0)
        audit = gate.audit_history(self.task_id, self.scope)
        self.assertEqual(len(audit), 1)
        self.assertEqual(audit[0].action, ProtectedAction.EXTERNAL_REQUEST)
        self.assertFalse(audit[0].allowed)

    def test_granted_effect_executed_once_inside_durable_gate(self):
        driver, gate = self.make_driver(granted=True)
        opened = driver.tool_call("browser_open_tab",
                                  {"url": "https://example.com/new"})
        self.assertEqual(opened["status"], "OPENED")
        self.assertEqual(driver.tool_call("browser_click",
                                          {"role": "button", "name": "Open"})
                         ["status"], "CLICK_ATTEMPTED")
        self.assertEqual(len(driver._current()[1]._locator.actions), 1)
        audit = gate.audit_history(self.task_id, self.scope)
        self.assertEqual(len(audit), 2)
        self.assertTrue(all(event.allowed for event in audit))


if __name__ == "__main__":
    unittest.main()
