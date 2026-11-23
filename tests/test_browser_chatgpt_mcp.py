"""WEB-18: real MCP v2 client protocol, fake isolated browser/real SQLite grants."""

import asyncio
from contextlib import contextmanager
import json
from pathlib import Path
import tempfile
from threading import Event
import unittest

try:
    from mcp import Client
    from mcp.types import ImageContent
    from mcp.server import MCPServer
except ImportError:  # The core intentionally has no MCP runtime dependency.
    Client = None
    ImageContent = None
    MCPServer = None

from ai_agent_engine.browser_chatgpt_mcp import create_browser_chatgpt_mcp
from ai_agent_engine.browser_owner_mcp import (
    bind_owner_browser_session, create_inprocess_owner_browser_mcp,
)
from ai_agent_engine.browser_operator import BrowserHold, BrowserOperator, BrowserPolicy
from ai_agent_engine.task_api import OwnerScope, TaskInbox, parse_submission
from ai_agent_engine.task_assignment import WorkspaceRoot
from ai_agent_engine.task_browser_tools import scoped_task_browser_tools
from ai_agent_engine.task_permissions import ActionGrant, ProtectedAction, TaskPermissionGate
from ai_agent_engine.task_state import TaskState
from ai_agent_engine.task_storage import SQLiteTaskStore, StorageUnavailable
from tests.test_browser_operator import FakeContext, FakePage


@unittest.skipUnless(MCPServer is not None, "optional MCP SDK v2 not installed")
class BrowserChatGPTMCPTests(unittest.IsolatedAsyncioTestCase):
    def setUp(self):
        self.temp = tempfile.TemporaryDirectory(prefix="ae-web18-chatgpt-mcp-")
        root = Path(self.temp.name)
        self.task_dir = root / "tasks"
        self.task_dir.mkdir(mode=0o700)
        (self.task_dir / "slot").mkdir(mode=0o700)
        self.profile_dir = root / "leases"
        self.profile_dir.mkdir(mode=0o700)
        (self.profile_dir / "owner-chrome").mkdir(mode=0o700)
        self.scope = OwnerScope("owner-a", frozenset({"project-a"}))
        self.inbox = TaskInbox(store=SQLiteTaskStore(root / "tasks.sqlite"),
                               workspace_root=WorkspaceRoot(self.task_dir))
        task = parse_submission(json.dumps({
            "project_id": "project-a", "title": "MCP browser owner task",
            "prompt": "Use a disposable synthetic page only",
        }).encode())
        self.task_id = self.inbox.accept(task, self.scope).task_id
        self.inbox.claim_task(self.task_id, "worker-a", "slot", self.scope)
        self.inbox.transition_state(self.task_id, TaskState.RUNNING, self.scope,
                                    actor_id="worker-a")
        self.context = FakeContext(FakePage("https://example.com/project-a/original"))
        self.policy = BrowserPolicy(("example.com",), allowed_url_prefixes=(
            "https://example.com/project-a",))
        self.grants = (ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST)
        self.connections = 0

    def tearDown(self):
        self.inbox.close()
        self.temp.cleanup()

    @contextmanager
    def fake_connect(self, policy, **kwargs):
        self.connections += 1
        yield BrowserOperator(self.context, policy, **kwargs)

    def make_factory(self):
        gate = TaskPermissionGate(self.inbox, grants=tuple(
            ActionGrant(self.task_id, "worker-a", action) for action in self.grants))

        def factory():
            return scoped_task_browser_tools(
                self.inbox, self.scope, task_id=self.task_id,
                worker_id="worker-a", gate=gate, policy=self.policy,
                browser_lock_root=WorkspaceRoot(self.profile_dir),
                browser_lock_name="owner-chrome", connect=self.fake_connect)

        return factory, gate

    def make_server(self):
        factory, gate = self.make_factory()
        return create_browser_chatgpt_mcp(factory), gate

    async def test_real_mcp_protocol_tool_listing_and_lazy_session(self):
        server, _ = self.make_server()
        async with Client(server) as client:
            info = await client.list_tools()
            by_name = {tool.name: tool for tool in info.tools}
            self.assertEqual(len(by_name), 17)
            self.assertIn("browser_observe", by_name)
            self.assertIn("browser_visual_click", by_name)
            self.assertNotIn("screenshot_id", by_name["browser_visual_click"].input_schema["properties"])
            self.assertTrue(by_name["browser_tabs"].annotations.read_only_hint)
            self.assertFalse(by_name["browser_click"].annotations.read_only_hint)
            self.assertEqual(self.connections, 0)  # no access on tool discovery
            tabs = await client.call_tool("browser_tabs")
            self.assertFalse(tabs.is_error)
            self.assertEqual(self.connections, 1)
        self.assertFalse(self.context.pages[0].is_closed())

    async def test_mcp_image_to_click_full_cycle_with_sqlite_grants(self):
        server, gate = self.make_server()
        async with Client(server) as client:
            opened = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertFalse(opened.is_error)
            observed = await client.call_tool("browser_observe")
            self.assertFalse(observed.is_error)
            images = [p for p in observed.content if isinstance(p, ImageContent)]
            self.assertEqual(len(images), 1)
            self.assertEqual(images[0].mime_type, "image/png")
            self.assertTrue(observed.content[0].text.startswith('{"status":"OBSERVED_NOT_ACKNOWLEDGED"'))
            clicked = await client.call_tool("browser_visual_click", {"x": 120, "y": 80})
            self.assertFalse(clicked.is_error)
            self.assertEqual(self.context.pages[-1].mouse.actions, [("click", 120, 80)])
            replay = await client.call_tool("browser_visual_click", {"x": 120, "y": 80})
            self.assertTrue(replay.is_error)
            self.assertIn("STALE_VISUAL_FRAME", replay.content[0].text)
            self.assertEqual(self.inbox.state(self.task_id, self.scope), TaskState.RUNNING)
            self.assertEqual([e.action for e in gate.audit_history(
                self.task_id, self.scope)], [
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST,
                ])

    async def test_screen_export_needs_independent_external_grant(self):
        self.grants = (ProtectedAction.EXECUTE_TOOL,)
        server, gate = self.make_server()
        async with Client(server) as client:
            denied = await client.call_tool("browser_observe")
            self.assertTrue(denied.is_error)
            self.assertIn("BROWSER_TOOL_UNAVAILABLE", denied.content[0].text)
            self.assertEqual(len([p for p in denied.content
                                  if isinstance(p, ImageContent)]), 0)
            self.assertEqual([e.action for e in gate.audit_history(
                self.task_id, self.scope)], [
                    ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXTERNAL_REQUEST])

    async def test_model_cannot_click_after_unrelated_tool_call(self):
        server, _ = self.make_server()
        async with Client(server) as client:
            await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            await client.call_tool("browser_observe")
            await client.call_tool("browser_tabs")
            click = await client.call_tool("browser_visual_click", {"x": 1, "y": 1})
            self.assertTrue(click.is_error)
            self.assertEqual(self.context.pages[-1].mouse.actions, [])

    async def test_out_of_scope_request_does_not_touch_browser(self):
        server, _ = self.make_server()
        async with Client(server) as client:
            result = await client.call_tool("browser_open_tab", {
                "url": "https://other.example/project-a"})
            self.assertTrue(result.is_error)
            self.assertEqual(len(self.context.pages), 1)

    async def test_page_snapshot_disclosure_requires_separate_external_grant(self):
        self.context.pages[0]._locator._tree = "- textbox Owner private note: SECRET_OWNER_NOTE"
        self.grants = (ProtectedAction.EXECUTE_TOOL,)
        server, gate = self.make_server()
        async with Client(server) as client:
            selected = await client.call_tool("browser_select_tab", {"tab_id": "tab-1"})
            self.assertFalse(selected.is_error)
            denied = await client.call_tool("browser_snapshot")
            self.assertTrue(denied.is_error)
            self.assertIn("BROWSER_TOOL_UNAVAILABLE", denied.content[0].text)
            self.assertNotIn("SECRET_OWNER_NOTE", denied.content[0].text)
        self.assertEqual([e.action for e in gate.audit_history(
            self.task_id, self.scope)], [
                ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXECUTE_TOOL,
                ProtectedAction.EXTERNAL_REQUEST,
            ])

    async def test_page_snapshot_export_with_both_grants_is_audited(self):
        self.context.pages[0]._locator._tree = "- textbox Owner approved note"
        server, gate = self.make_server()
        async with Client(server) as client:
            selected = await client.call_tool("browser_select_tab", {"tab_id": "tab-1"})
            self.assertFalse(selected.is_error)
            exported = await client.call_tool("browser_snapshot")
            self.assertFalse(exported.is_error)
            self.assertIn("Owner approved note", exported.content[0].text)
        self.assertEqual([e.action for e in gate.audit_history(
            self.task_id, self.scope)], [
                ProtectedAction.EXECUTE_TOOL, ProtectedAction.EXECUTE_TOOL,
                ProtectedAction.EXTERNAL_REQUEST,
            ])

    async def test_uncertain_browser_effect_fences_followup_without_replay(self):
        @contextmanager
        def connect_uncertain(policy, **kwargs):
            class UncertainBrowser(BrowserOperator):
                def tool_call(self, name, arguments):
                    if name == "browser_open_tab":
                        raise BrowserHold("NAVIGATION_UNCERTAIN")
                    return super().tool_call(name, arguments)

            yield UncertainBrowser(self.context, policy, **kwargs)

        self.fake_connect = connect_uncertain
        server, _ = self.make_server()
        async with Client(server) as client:
            uncertain = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertTrue(uncertain.is_error)
            self.assertIn("NAVIGATION_UNCERTAIN", uncertain.content[0].text)
            blocked = await client.call_tool("browser_tabs")
            self.assertTrue(blocked.is_error)
            self.assertIn("BROWSER_OUTCOME_UNCERTAIN", blocked.content[0].text)

    async def test_unknown_mutation_exception_fences_followup_without_details(self):
        @contextmanager
        def connect_broken(policy, **kwargs):
            class BrokenBrowser(BrowserOperator):
                def tool_call(self, name, arguments):
                    if name == "browser_open_tab":
                        raise RuntimeError("private browser session details")
                    return super().tool_call(name, arguments)

            yield BrokenBrowser(self.context, policy, **kwargs)

        self.fake_connect = connect_broken
        server, _ = self.make_server()
        async with Client(server) as client:
            failed = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertTrue(failed.is_error)
            self.assertIn("BROWSER_TOOL_UNAVAILABLE", failed.content[0].text)
            self.assertNotIn("private browser", failed.content[0].text)
            blocked = await client.call_tool("browser_tabs")
            self.assertTrue(blocked.is_error)
            self.assertIn("BROWSER_OUTCOME_UNCERTAIN", blocked.content[0].text)

    async def test_task_end_revokes_mcp_access_without_ack(self):
        server, _ = self.make_server()
        async with Client(server) as client:
            await client.call_tool("browser_tabs")
            self.inbox.transition_state(self.task_id, TaskState.FAILED,
                                        self.scope, actor_id="worker-a")
            denied = await client.call_tool("browser_tabs")
            self.assertTrue(denied.is_error)
            self.assertIn("TASK_NOT_RUNNING", denied.content[0].text)

    async def test_parallel_mcp_calls_cannot_queue_behind_unknown_mutation(self):
        entered, release = Event(), Event()
        attempts = []

        @contextmanager
        def connect_uncertain_slow(policy, **kwargs):
            class SlowMutation(BrowserOperator):
                def tool_call(self, name, arguments):
                    if name == "browser_open_tab":
                        attempts.append(name)
                        entered.set()
                        release.wait(timeout=3)
                        raise BrowserHold("ACTION_UNCERTAIN")
                    return super().tool_call(name, arguments)
            yield SlowMutation(self.context, policy, **kwargs)

        self.fake_connect = connect_uncertain_slow
        server, _ = self.make_server()
        async with Client(server) as client:
            ongoing = asyncio.create_task(client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"}))
            self.assertTrue(await asyncio.to_thread(entered.wait, 2))
            # A second call must NOT enter a queued threadpool task.
            blocked = await asyncio.wait_for(client.call_tool(
                "browser_open_tab", {
                    "url": "https://example.com/project-a/new"}), timeout=2)
            self.assertTrue(blocked.is_error)
            self.assertIn("BROWSER_BUSY", blocked.content[0].text)
            release.set()
            first = await ongoing
            self.assertTrue(first.is_error)
            self.assertIn("ACTION_UNCERTAIN", first.content[0].text)
            self.assertEqual(attempts, ["browser_open_tab"])
            later = await client.call_tool("browser_tabs")
            self.assertTrue(later.is_error)
            self.assertIn("BROWSER_OUTCOME_UNCERTAIN", later.content[0].text)

    async def test_inprocess_owner_binding_reuses_one_open_task_inbox(self):
        _, gate = self.make_factory()
        with self.assertRaises(StorageUnavailable):
            # A second SQLiteTaskStore on this same DB must remain locked.
            SQLiteTaskStore(self.inbox._store.path)
        server = create_inprocess_owner_browser_mcp(
            self.inbox, self.scope, task_id=self.task_id,
            worker_id="worker-a", permission_gate=gate, policy=self.policy,
            browser_lock_root=WorkspaceRoot(self.profile_dir),
            browser_lock_name="owner-chrome", connect=self.fake_connect)
        self.assertEqual(self.connections, 0)
        async with Client(server) as client:
            tabs = await client.call_tool("browser_tabs")
            self.assertFalse(tabs.is_error)
            self.assertEqual(self.connections, 1)
            allowed = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertFalse(allowed.is_error)
        self.assertEqual(self.inbox.state(self.task_id, self.scope),
                         TaskState.RUNNING)
        self.assertEqual(len(self.context.pages), 2)

    async def test_owner_binding_rejects_wrong_worker_and_ended_task(self):
        _, gate = self.make_factory()
        bound = dict(
            inbox=self.inbox, scope=self.scope, task_id=self.task_id,
            permission_gate=gate, policy=self.policy,
            browser_lock_root=WorkspaceRoot(self.profile_dir),
            browser_lock_name="owner-chrome", connect=self.fake_connect)
        with self.assertRaises(BrowserHold) as err:
            bind_owner_browser_session(worker_id="other-worker", **bound)
        self.assertEqual(err.exception.code, "TASK_NOT_RUNNING")
        server = create_inprocess_owner_browser_mcp(
            worker_id="worker-a", **bound)
        self.inbox.transition_state(self.task_id, TaskState.FAILED,
                                    self.scope, actor_id="worker-a")
        async with Client(server) as client:
            denied = await client.call_tool("browser_tabs")
            self.assertTrue(denied.is_error)
            self.assertIn("TASK_NOT_RUNNING", denied.content[0].text)
        self.assertEqual(self.connections, 0)

    async def test_owner_binding_does_not_mint_revoked_grants(self):
        _, gate = self.make_factory()
        server = create_inprocess_owner_browser_mcp(
            self.inbox, self.scope, task_id=self.task_id,
            worker_id="worker-a", permission_gate=gate,
            policy=self.policy,
            browser_lock_root=WorkspaceRoot(self.profile_dir),
            browser_lock_name="owner-chrome", connect=self.fake_connect)
        gate.revoke(self.scope, ActionGrant(
            self.task_id, "worker-a", ProtectedAction.EXECUTE_TOOL))
        async with Client(server) as client:
            denied = await client.call_tool("browser_open_tab", {
                "url": "https://example.com/project-a/new"})
            self.assertTrue(denied.is_error)
        self.assertEqual(len(self.context.pages), 1)
        self.assertEqual([event.allowed for event in gate.audit_history(
            self.task_id, self.scope)], [False])

    async def test_cancelled_unknown_operation_freezes_session_no_replay(self):
        entered, release = Event(), Event()

        @contextmanager
        def connect_slow(policy, **kwargs):
            class SlowBrowser(BrowserOperator):
                def tool_call(self, name, arguments):
                    if name == "browser_tabs":
                        entered.set()
                        release.wait(timeout=3)
                    return super().tool_call(name, arguments)

            yield SlowBrowser(self.context, policy, **kwargs)

        self.fake_connect = connect_slow
        server, _ = self.make_server()
        async with Client(server) as client:
            pending = asyncio.create_task(client.call_tool("browser_tabs"))
            self.assertTrue(await asyncio.to_thread(entered.wait, 2))
            pending.cancel()
            with self.assertRaises(asyncio.CancelledError):
                await pending
            release.set()
            after = await client.call_tool("browser_tabs")
            self.assertTrue(after.is_error)
            self.assertIn("BROWSER_OUTCOME_UNCERTAIN", after.content[0].text)
