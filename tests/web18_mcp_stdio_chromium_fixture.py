"""Strictly isolated WEB-18 MCP stdio + real Chromium subprocess smoke.

Requires AE_WEB18_TEST_STDIO_CHROMIUM=1 and creates a fresh test task,
SQLite database and headless browser. Every HTTPS route is fulfilled by
synthetic HTML or aborted. Never connects to an owner's Chrome or Netcup.
"""
from contextlib import contextmanager
import json
import os
from pathlib import Path
import shutil
import tempfile

from ai_agent_engine.browser_chatgpt_mcp import run_private_browser_mcp_stdio
from ai_agent_engine.browser_operator import BrowserOperator, BrowserPolicy
from ai_agent_engine.task_api import OwnerScope, TaskInbox, parse_submission
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_browser_tools import scoped_task_browser_tools
from ai_agent_engine.task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from ai_agent_engine.task_state import TaskState
from ai_agent_engine.task_storage import SQLiteTaskStore
from tests.test_browser_operator_chromium import ORIGINAL_HTML, PROJECT_HTML


def main():
    if os.environ.get("AE_WEB18_TEST_STDIO_CHROMIUM") != "1":
        raise SystemExit("ISOLATED_CHROMIUM_SMOKE_DISABLED")

    # The runtime is intentionally opt-in and Linux-specific. The task store
    # relies on Linux flock; never use a real user's task database or profile.
    from playwright.sync_api import sync_playwright
    executable = os.environ.get("AE_WEB18_CHROMIUM_EXECUTABLE") or (
        shutil.which("google-chrome") or shutil.which("chromium"))
    if not executable:
        raise SystemExit("ISOLATED_CHROMIUM_EXECUTABLE_MISSING")

    with tempfile.TemporaryDirectory(prefix="ae-web18-stdio-real-chromium-") as folder:
        root = Path(folder)
        tasks_dir = root / "tasks"
        tasks_dir.mkdir(mode=0o700)
        (tasks_dir / "slot").mkdir(mode=0o700)
        lease_dir = root / "browser-leases"
        lease_dir.mkdir(mode=0o700)
        (lease_dir / "disposable").mkdir(mode=0o700)

        scope = OwnerScope("synthetic-owner", frozenset({"synthetic-project"}))
        inbox = TaskInbox(store=SQLiteTaskStore(root / "tasks.sqlite"),
                          workspace_root=WorkspaceRoot(tasks_dir))
        try:
            submission = parse_submission(json.dumps({
                "project_id": "synthetic-project",
                "title": "Private MCP browser stdio smoke",
                "prompt": "Test only route-fulfilled synthetic HTML"
            }).encode("utf-8"))
            task_id = inbox.accept(submission, scope).task_id
            inbox.claim_task(task_id, "synthetic-worker", "slot", scope)
            inbox.transition_state(task_id, TaskState.RUNNING, scope,
                                   actor_id="synthetic-worker")
            gate = TaskPermissionGate(inbox, grants=tuple(
                ActionGrant(task_id, "synthetic-worker", action) for action in (
                    ProtectedAction.EXECUTE_TOOL,
                    ProtectedAction.EXTERNAL_REQUEST)))
            policy = BrowserPolicy(("example.com",), allowed_url_prefixes=(
                "https://example.com/project-a",))

            @contextmanager
            def isolated_browser_session():
                # All synchronous Playwright commands, including launch and
                # cleanup, run on BrowserMCPBridge's *single worker thread*.
                with sync_playwright() as playwright:
                    browser = playwright.chromium.launch(
                        executable_path=executable, headless=True)
                    try:
                        context = browser.new_context(
                            viewport={"width": 800, "height": 600},
                            accept_downloads=False, service_workers="block")

                        def serve(route):
                            url = route.request.url
                            if url == "https://example.com/project-a/original":
                                route.fulfill(status=200, content_type="text/html",
                                              body=ORIGINAL_HTML)
                            elif url == "https://example.com/project-a/new":
                                route.fulfill(status=200, content_type="text/html",
                                              body=PROJECT_HTML)
                            else:
                                route.abort()  # no external site or API contacted

                        context.route("**/*", serve)
                        original = context.new_page()
                        original.goto("https://example.com/project-a/original")

                        @contextmanager
                        def connect_synthetic(approved_policy, **kwargs):
                            yield BrowserOperator(context, approved_policy, **kwargs)

                        with scoped_task_browser_tools(
                                inbox, scope, task_id=task_id,
                                worker_id="synthetic-worker", gate=gate,
                                policy=policy,
                                browser_lock_root=WorkspaceRoot(lease_dir),
                                browser_lock_name="disposable",
                                connect=connect_synthetic) as tools:
                            yield tools
                        # Failed final checks intentionally kill the subprocess.
                        assert not original.is_closed(), "original tab was closed"
                        assert original.get_by_role(
                            "textbox", name="Original draft").input_value() == (
                                "preserve owner draft"), "original draft changed"
                        assert len(context.pages) == 1, "managed tab was not cleaned up"
                        assert inbox.state(task_id, scope) is TaskState.RUNNING, (
                            "browser tool acknowledged or ended task")
                    finally:
                        browser.close()

            run_private_browser_mcp_stdio(isolated_browser_session)
        finally:
            inbox.close()


if __name__ == "__main__":
    main()
