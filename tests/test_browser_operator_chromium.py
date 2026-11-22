"""Opt-in real Chromium E2E against route-fulfilled, synthetic HTTPS pages.

AE_WEB18_CHROMIUM_SMOKE=1 enables this on a disposable GitHub Actions runner.
It neither attaches to the owner's Chrome nor reaches any real site/API.
"""

from contextlib import contextmanager
from base64 import b64decode
import json
import os
from pathlib import Path
import shutil
import tempfile
import unittest

from ai_agent_engine.browser_operator import BrowserHold, BrowserOperator, BrowserPolicy
from ai_agent_engine.browser_visual_agent import BrowserVisualAgent
from ai_agent_engine.browser_local_vision import LoopbackVisionConfig, LoopbackVisionPlanner
from ai_agent_engine.task_api import OwnerScope, TaskInbox, parse_submission
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_browser_tools import scoped_task_browser_tools
from ai_agent_engine.task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from ai_agent_engine.task_state import TaskState
from ai_agent_engine.task_storage import SQLiteTaskStore


ORIGINAL_HTML = """<!doctype html><html><body>
<label>Original draft <textarea aria-label="Original draft">preserve owner draft</textarea></label>
</body></html>"""
PROJECT_HTML = """<!doctype html><html><body>
<button id="act" style="position:absolute;left:20px;top:20px;width:120px;height:60px"
  onclick="document.querySelector('#result').textContent='Clicked once'">Click me</button>
<div id="result" style="position:absolute;left:20px;top:100px">Waiting</div>
<input aria-label="Task note" type="text">
</body></html>"""


@unittest.skipUnless(os.environ.get("AE_WEB18_CHROMIUM_SMOKE") == "1",
                     "real Chromium smoke is opt-in on an isolated runner")
class RealChromiumBrowserTests(unittest.TestCase):
    def test_real_chromium_vision_task_scoped_and_no_external_network(self):
        try:
            from playwright.sync_api import sync_playwright
        except ImportError:
            self.fail("Playwright must be installed for opt-in real Chromium test")
        executable = os.environ.get("AE_WEB18_CHROMIUM_EXECUTABLE") or (
            shutil.which("google-chrome") or shutil.which("chromium"))
        self.assertTrue(executable, "real Chromium executable not found")
        requested = []
        served = []
        with tempfile.TemporaryDirectory(prefix="ae-web18-chromium-") as folder:
            root = Path(folder)
            tasks = root / "tasks"
            tasks.mkdir(mode=0o700)
            (tasks / "one").mkdir(mode=0o700)
            profiles = root / "profile-locks"
            profiles.mkdir(mode=0o700)
            (profiles / "ephemeral").mkdir(mode=0o700)
            scope = OwnerScope("owner-test", frozenset({"synthetic"}))
            inbox = TaskInbox(store=SQLiteTaskStore(root / "task.sqlite"),
                              workspace_root=WorkspaceRoot(tasks))
            try:
                task = parse_submission(json.dumps({
                    "project_id": "synthetic", "title": "Disposable Chromium test",
                    "prompt": "Observe a synthetic page; click one button",
                }).encode())
                task_id = inbox.accept(task, scope).task_id
                inbox.claim_task(task_id, "worker-test", "one", scope)
                inbox.transition_state(task_id, TaskState.RUNNING, scope,
                                       actor_id="worker-test")
                gate = TaskPermissionGate(inbox, grants=tuple(
                    ActionGrant(task_id, "worker-test", action) for action in (
                        ProtectedAction.EXECUTE_TOOL,
                        ProtectedAction.EXTERNAL_REQUEST)))
                policy = BrowserPolicy(("example.com",), allowed_url_prefixes=(
                    "https://example.com/project-a",))
                with sync_playwright() as playwright:
                    # Launches a new ephemeral browser, never CDP-attaches to
                    # existing profiles, cookies, draft tabs or owner login.
                    browser = playwright.chromium.launch(
                        executable_path=executable, headless=True)
                    try:
                        context = browser.new_context(
                            viewport={"width": 800, "height": 600},
                            accept_downloads=False, service_workers="block")

                        def serve(route):
                            url = route.request.url
                            requested.append(url)
                            if url == "https://example.com/project-a/original":
                                served.append(url)
                                route.fulfill(status=200, content_type="text/html",
                                              body=ORIGINAL_HTML)
                            elif url == "https://example.com/project-a/new":
                                served.append(url)
                                route.fulfill(status=200, content_type="text/html",
                                              body=PROJECT_HTML)
                            else:
                                route.abort()  # no request can reach the network

                        context.route("**/*", serve)
                        original = context.new_page()
                        original.goto("https://example.com/project-a/original")

                        @contextmanager
                        def connect_disposable(approved_policy, **kwargs):
                            yield BrowserOperator(context, approved_policy, **kwargs)

                        with scoped_task_browser_tools(
                                inbox, scope, task_id=task_id,
                                worker_id="worker-test", gate=gate,
                                policy=policy,
                                browser_lock_root=WorkspaceRoot(profiles),
                                browser_lock_name="ephemeral",
                                connect=connect_disposable) as tools:
                            seen_model_calls = []

                            def fake_local_model(payload):
                                query = json.loads(payload)
                                seen_model_calls.append(query)
                                content = query["messages"][1]["content"]
                                if len(seen_model_calls) == 1:
                                    self.assertEqual(len(content), 1)
                                    decision = {"tool": "browser_open_tab", "arguments": {
                                        "url": "https://example.com/project-a/new"}}
                                elif len(seen_model_calls) == 2:
                                    self.assertIn("Click me", content[0]["text"])
                                    self.assertGreater(len(b64decode(
                                        content[1]["image_url"]["url"].split(",", 1)[1])),
                                        100)
                                    decision = {"tool": "browser_visual_click",
                                                "arguments": {"x": 60, "y": 45}}
                                else:
                                    decision = {"final_text": "Synthetic action reported"}
                                return 200, json.dumps({"model": "vision-smoke", "choices": [{
                                    "finish_reason": "stop", "message": {
                                        "role": "assistant", "content": json.dumps(decision)}}
                                ]}).encode()

                            planner = LoopbackVisionPlanner(
                                LoopbackVisionConfig("vision-smoke"),
                                goal="Click the button on synthetic project-a",
                                transport=fake_local_model)
                            result = BrowserVisualAgent(tools, planner, max_turns=4).run()
                            self.assertEqual(result.status,
                                             "REPORTED_NOT_ACKNOWLEDGED")
                            self.assertEqual(result.actions, 2)
                            self.assertEqual(len(seen_model_calls), 3)
                            page = context.pages[-1]
                            self.assertEqual(page.locator("#result").inner_text(),
                                             "Clicked once")
                            self.assertEqual(original.get_by_role(
                                "textbox", name="Original draft").input_value(),
                                "preserve owner draft")
                            self.assertEqual(inbox.state(task_id, scope),
                                             TaskState.RUNNING)
                            frame = tools.visual_observe()
                            with self.assertRaises(BrowserHold):
                                tools.visual_action(frame, "browser_navigate", {
                                    "url": "https://example.com/project-b"})
                            # A new image is required after any attempted action.
                            frame = tools.visual_observe()
                            tools.visual_action(frame, "browser_close_tab", {
                                "tab_id": frame.tab_id})
                            self.assertEqual(context.pages, [original])
                            self.assertTrue(all(event.allowed for event in
                                                gate.audit_history(task_id, scope)
                                                if event.action is
                                                ProtectedAction.EXTERNAL_REQUEST))
                        self.assertEqual(served, [
                            "https://example.com/project-a/original",
                            "https://example.com/project-a/new",
                        ])
                        self.assertGreaterEqual(len(requested), len(served))
                    finally:
                        browser.close()
            finally:
                inbox.close()


if __name__ == "__main__":
    unittest.main()
