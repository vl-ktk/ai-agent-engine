"""Explicit opt-in WEB-18 private MCP pilot with disposable Chromium.

This is a self-contained *synthetic-only* testing endpoint. It creates its
own task, SQLite, 0700 workspace, 0600 DB, 0700 browser lease and headless
Chromium. It cannot attach to a real user profile or existing TaskInbox.
All website requests are fulfilled by fixed HTML or aborted. It is NOT an
owner authentication service, production connector or ChatGPT Web automation.
"""
from contextlib import contextmanager
import argparse
import json
from pathlib import Path
import shutil
import sys
import tempfile

from ai_agent_engine.browser_chatgpt_mcp import run_private_browser_mcp_stdio
from ai_agent_engine.browser_operator import BrowserOperator, BrowserPolicy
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


def run_synthetic_pilot():
    # This module cannot accept real addresses, cookies or existing profile
    # paths. It intentionally owns a fresh SQLite DB and ephemeral browser.
    if not sys.platform.startswith("linux"):
        raise SystemExit("LINUX_ONLY_SYNTHETIC_PILOT")

    from playwright.sync_api import sync_playwright
    executable = shutil.which("google-chrome") or shutil.which("chromium")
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
                        # Explicit checks must work even with Python -O.
                        # Do not leak synthetic page contents on failure.
                        if (original.is_closed()
                                or original.get_by_role(
                                    "textbox", name="Original draft"
                                ).input_value() != "preserve owner draft"
                                or len(context.pages) != 1
                                or inbox.state(task_id, scope)
                                is not TaskState.RUNNING):
                            raise RuntimeError("SYNTHETIC_PILOT_INTEGRITY_HOLD")
                    finally:
                        browser.close()

            run_private_browser_mcp_stdio(isolated_browser_session)
        finally:
            inbox.close()


def main(argv=None):
    parser = argparse.ArgumentParser(
        description="One-use private synthetic MCP/Chromium pilot, no live websites")
    parser.add_argument("--confirm-synthetic-only", action="store_true",
                        help="required: acknowledge use of disposable test data only")
    args = parser.parse_args(argv)
    if not args.confirm_synthetic_only:
        parser.error("explicit --confirm-synthetic-only is required")
    run_synthetic_pilot()


if __name__ == "__main__":
    main()
